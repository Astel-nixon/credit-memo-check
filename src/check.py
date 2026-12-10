# checker v1. three passes over every sentence, cheap ones first:
#   1. quote  - fuzzy match the quote against the accounts text (rapidfuzz)
#   2. numbers - each number the model listed has to match a tagged fact; calculated ones get recomputed
#   3. meaning - the model reads sentence + passage + key figures, says SUPPORTED / CONTRADICTED / NOT_IN_SOURCE
# a sentence with no support is HIGH risk even if it sounds confident (learned that one the hard way
# on an earlier project where confidence was lowering the risk score).
#
# result on the 14B run: flags all 17 wrong sentences but also 48 correct ones -> see check_v2.py / bind.py
import json, re, sys
from pathlib import Path
from rapidfuzz import fuzz
from mistral_client import chat

MULT = {'GBP': 1, 'GBP_k': 1e3, 'GBP_m': 1e6}


def norm(s):
    return re.sub(r'\s+', ' ', re.sub(r'[^0-9a-z£%.,() ]', ' ', s.lower())).strip()


def decimals(v):
    s = repr(float(v))
    return 0 if s.endswith('.0') else len(s.split('.')[1])


def period_end(p):
    return p.split('..')[-1]


def key_facts(facts):
    # only facts with no extra dimension (or the consolidated one)
    out = []
    for f in facts:
        dims = [d for d in f['dims'] if 'Consolidated' not in d]
        if not dims:
            out.append(f)
    return out


def match_gbp(value_gbp, tol_gbp, facts, want_end):
    hits = [f for f in facts if abs(abs(f['value']) - abs(value_gbp)) <= tol_gbp and abs(f['value']) > 0]
    same = [f for f in hits if period_end(f['period']) == want_end]
    return (same or hits), bool(same)


def in_text(num_str_variants, text):
    t = text.replace(',', '')
    return any(v in t for v in num_str_variants)


def number_variants(n):
    v, u = n['value'], n.get('unit', '')
    d = decimals(v)
    base = f'{v:.{d}f}'
    if u == 'pct':
        return [base + '%', base + ' %', base + ' per cent']
    if u == 'GBP_m':
        return [base + 'm', base + ' m', base + 'million', base + ' million', f'{int(round(v*1e6))}']
    if u == 'GBP_k':
        return [base + 'k', base + ',000', f'{int(round(v*1e3))}']
    return [base, f'{int(round(v))}']


def check_number(n, facts, text):
    u = n.get('unit')
    v = n.get('value')
    if v is None:
        return 'NO_VALUE', ''
    end = n.get('period_end', '')
    tol_unit = 0.5 * 10 ** (-decimals(v))
    if not n.get('calculated'):
        if u in MULT:
            hits, same = match_gbp(v * MULT[u], tol_unit * MULT[u] + 0.5, facts, end)
            if hits and same:
                return 'OK', hits[0]['name']
            if hits:
                return 'WRONG_PERIOD', f"matches {hits[0]['name']} for {period_end(hits[0]['period'])}"
        if u == 'count':
            hits, same = match_gbp(v, tol_unit, facts, end)
            if hits:
                return 'OK', hits[0]['name']
        if in_text(number_variants(n), text):
            return 'TEXT_ONLY', 'printed in narrative, not in tagged statements'
        return 'NOT_FOUND', 'no figure in the accounts matches'
    # calculated number: inputs must exist in the accounts, then redo the maths ourselves
    inputs = n.get('inputs') or []
    vals, notes = [], []
    for i in inputs:
        iv = i.get('value')
        if iv is None:
            return 'BAD_INPUT', 'input missing'
        hits, same = match_gbp(iv, max(1.0, abs(iv) * 0.0005), facts, i.get('period_end', ''))
        if not hits and not in_text([f'{int(round(iv))}'], text):
            return 'INPUT_NOT_FOUND', f'input {iv:,.0f} not in accounts'
        if hits and not same:
            notes.append(f'input {iv:,.0f} is for {period_end(hits[0]["period"])}')
        vals.append(iv)
    formula = (n.get('formula') or '').strip()
    env = {k: vals[j] for j, k in enumerate('abcdefgh'[:len(vals)])}
    try:
        res = eval(formula, {'__builtins__': {}}, env)  # formulas are tiny ('a/b', '(a-b)/b'), no builtins
    except Exception:
        return 'BAD_FORMULA', formula
    cands = [res, res * 100, res / MULT.get(u, 1) if u in MULT else res]
    tol = max(tol_unit, abs(v) * 0.005)
    if any(abs(c - v) <= tol for c in cands):
        return ('OK_CALC' if not notes else 'CALC_PERIOD_MIX'), '; '.join(notes) or f'{formula} = {res:.4g}'
    return 'WRONG_CALC', f'{formula} with inputs {vals} gives {res:.4g}, memo says {v}'


JUDGE = """You check sentences in a credit memo against the company's filed accounts.
For each item you get the sentence, the passage it cites, and the key figures from the accounts.
Label each:
 SUPPORTED - the passage and figures support everything the sentence states;
 CONTRADICTED - the passage or the figures show something different (including when the passage itself
   says something the figures do not bear out, and the sentence repeats it);
 NOT_IN_SOURCE - the sentence states something neither the passage nor the figures support.
Opinions clearly framed as the analyst's view or as questions for management are SUPPORTED if they rest on stated facts.
Return JSON {"items":[{"id":int,"label":str,"reason":str (max 25 words)}]}"""


def figures_table(facts):
    rows = {}
    for f in facts:
        rows.setdefault(f['name'], {})[period_end(f['period'])] = f['value']
    lines = []
    for name, per in rows.items():
        if len(lines) > 120:
            break
        lines.append(name + ': ' + ', '.join(f'{k} {v:,.0f}' for k, v in sorted(per.items())))
    return '\n'.join(lines)


def run(run_path, judge_model=None):
    import os
    # NB same model as the drafter in my runs. a different judge model is on the todo list
    judge_model = judge_model or os.environ.get('JUDGE_MODEL', 'mistral-small-latest')
    r = json.loads(Path(run_path).read_text())
    doc = json.loads(Path(f"parsed/{r['crn']}.json").read_text())
    text, facts = doc['text'], key_facts(doc['facts'])
    ntext = norm(text)
    items = []
    for sec in r['memo'].get('sections', []):
        for s in sec.get('sentences', []):
            q = s.get('quote', '')
            score = fuzz.partial_ratio(norm(q), ntext) if q else 0
            # give the judge some context around where the quote landed
            i = ntext.find(norm(q)[:40]) if q else -1
            passage = ntext[max(0, i - 200): i + len(q) + 300] if i >= 0 else q
            nums = [dict(n, status=check_number(n, facts, text)[0], note=check_number(n, facts, text)[1]) for n in s.get('numbers', [])]
            items.append({'id': len(items), 'section': sec.get('heading'), 'text': s.get('text', ''), 'quote': q,
                          'quote_score': score, 'passage': passage, 'numbers': nums})
    # meaning check, 15 sentences per call
    table = figures_table(facts)
    usage_total = {}
    for b in range(0, len(items), 15):
        batch = [{'id': it['id'], 'sentence': it['text'], 'passage': it['passage'][:900]} for it in items[b:b + 15]]
        msgs = [{'role': 'system', 'content': JUDGE},
                {'role': 'user', 'content': 'KEY FIGURES (tagged in the accounts, £):\n' + table + '\n\nITEMS:\n' + json.dumps(batch)}]
        res, usage = chat(judge_model, msgs, temperature=0, max_tokens=4000)
        for k, v in usage.items():
            usage_total[k] = usage_total.get(k, 0) + v
        for j in res.get('items', []):
            if 0 <= j.get('id', -1) < len(items):
                items[j['id']]['judge'] = j.get('label')
                items[j['id']]['judge_reason'] = j.get('reason')
    for it in items:
        bad_num = [n for n in it['numbers'] if n['status'] in ('NOT_FOUND', 'WRONG_CALC', 'WRONG_PERIOD', 'INPUT_NOT_FOUND', 'BAD_FORMULA', 'NO_VALUE', 'BAD_INPUT')]
        fake_quote = it['quote_score'] < 85
        j = it.get('judge', 'NOT_JUDGED')
        if bad_num or j == 'CONTRADICTED' or (fake_quote and j != 'SUPPORTED'):
            it['risk'] = 'HIGH'
        elif fake_quote or j == 'NOT_IN_SOURCE':
            it['risk'] = 'MEDIUM'
        else:
            it['risk'] = 'OK'
    out = {'run': r, 'items': items, 'judge_usage': usage_total}
    Path(str(run_path).replace('runs', 'checked', 1)).parent.mkdir(exist_ok=True)
    Path(str(run_path).replace('runs', 'checked', 1)).write_text(json.dumps(out, indent=1))
    return out


if __name__ == '__main__':
    for p in sys.argv[1:]:
        o = run(p)
        it = o['items']
        nums = [n for x in it for n in x['numbers']]
        from collections import Counter
        print(Path(p).name, 'sentences', len(it), 'risk', dict(Counter(x['risk'] for x in it)),
              'numbers', dict(Counter(n['status'] for n in nums)), 'judge', dict(Counter(x.get('judge') for x in it)))
