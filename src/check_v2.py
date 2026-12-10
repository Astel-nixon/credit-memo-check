"""Checker v2: number layer rebuilt after reviewing v1's false alarms by hand.

Changes from v1 (each one came from a false alarm or a miss in the first run):
 1. Numbers are read from the memo TEXT itself, not from the model's own list of its numbers.
    (v1 trusted that list; the model left out numbers it had got wrong.)
 2. Ground truth = every figure printed in the accounts (tagged or not) plus every change,
    %-change and ratio between two printed figures. Group figures win over parent-company ones.
    (v1 mixed the parent company's figures with the group's, which confused the judge.)
 3. Tag signs are ignored: a filer tagged positive operating cash flow as negative.
 4. Direction words ("fell 35%") are compared on size; units k/m/thousand/million are normalised.
A memo number that matches none of this is UNMATCHED and goes to a person."""
import json, re, sys, itertools
from pathlib import Path

NUM = re.compile(r'(?P<cur>£|GBP[ _]?)?\s?(?P<num>\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s?(?P<suf>%|pct|percentage points|per cent|m\b|million|k\b|thousand|bn)?', re.I)
SKIP_CTX = re.compile(r'(20\d\d|\b(19|20)\d\d-\d\d-\d\d|year|years|month|months|day|days|note|page|section|\d+-\d+ years)', re.I)


def parse_memo_numbers(text):
    out = []
    t = text.replace('**', '')
    for m in NUM.finditer(t):
        raw, suf, cur = m.group('num'), (m.group('suf') or '').lower(), m.group('cur')
        v = float(raw.replace(',', ''))
        tail = t[m.end():m.end() + 8].lower()
        if not cur and not suf:
            if re.fullmatch(r'(19|20)\d\d', raw):      # a year
                continue
            if re.match(r'\s?(-|to)?\s?\d?\s?(year|month|day|x\b)', tail) or v < 10 and not cur:
                continue
        if suf in ('%', 'pct', 'per cent', 'percentage points'):
            kind, val = 'pct', v
        else:
            mult = {'m': 1e6, 'million': 1e6, 'k': 1e3, 'thousand': 1e3, 'bn': 1e9}.get(suf, 1)
            if not cur and mult == 1 and v < 1000:
                continue
            kind, val = 'gbp', v * mult
        dec = len(raw.split('.')[1]) if '.' in raw else 0
        scale = 1 if kind == 'pct' else {'m': 1e6, 'million': 1e6, 'k': 1e3, 'thousand': 1e3, 'bn': 1e9}.get(suf, 1)
        out.append({'raw': m.group(0).strip(), 'kind': kind, 'value': val, 'dec': dec, 'suf': suf, 'scale': scale})
    return out


def source_numbers(doc):
    facts = doc['facts']
    names_cons = {f['name'] for f in facts if 'GroupCompanyDataDimension=Consolidated' in f['dims']}
    keep = []
    for f in facts:
        if f['name'] in names_cons and 'GroupCompanyDataDimension=Consolidated' not in f['dims']:
            continue                                            # parent-company figure shadowed by group figure
        keep.append(f)
    gbp = {abs(f['value']) for f in keep if abs(f['value']) >= 1}
    pct = set()
    # numbers printed in the text (incl. untagged statements)
    for m in re.finditer(r'(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s?(%|m\b|million|k\b)?', doc['text']):
        v = float(m.group(1).replace(',', ''))
        s = (m.group(2) or '').lower()
        if s == '%': pct.add(v)
        else: gbp.add(v * {'m': 1e6, 'million': 1e6, 'k': 1e3}.get(s, 1))
    # derived: changes between periods of the same item, and same-period ratios
    by = {}
    for f in keep:
        by.setdefault((f['name'], tuple(d for d in f['dims'] if 'Consolidated' not in d)), {})[f['period'].split('..')[-1]] = abs(f['value'])
    derived_gbp, derived_pct = set(), set()
    for k, per in by.items():
        vals = [per[p] for p in sorted(per)]
        for a, b in itertools.combinations(vals, 2):
            derived_gbp.add(abs(a - b))
            if a: derived_pct.add(abs(b - a) / a * 100)
            if b: derived_pct.add(abs(a - b) / b * 100)
    # text rows "x y" (current, prior)
    rows = re.findall(r'(\d{1,3}(?:,\d{3})+)\s*\)?\s*\(?\s*(\d{1,3}(?:,\d{3})+)', doc['text'])
    for a, b in rows:
        a, b = float(a.replace(',', '')), float(b.replace(',', ''))
        derived_gbp.add(abs(a - b))
        if b: derived_pct.add(abs(a - b) / b * 100)
        if a: derived_pct.add(abs(a - b) / a * 100)
    # standard credit ratios only (a free-for-all over every pair of figures matches almost anything)
    def series(name):
        return by.get((name, ()), {})
    turn = dict(series('TurnoverRevenue'))
    if not turn:   # turnover printed but not tagged: read the income statement row
        m = re.search(r'Turnover\s+(?:\d{1,2}\s+)?(\d{1,3}(?:,\d{3})+)\s+(\d{1,3}(?:,\d{3})+)', doc['text'])
        if m:
            ends = sorted({p.split('..')[-1] for f in keep for p in [f['period']] if '..' in p})[-2:]
            turn = {ends[-1]: float(m.group(1).replace(',', '')), ends[0]: float(m.group(2).replace(',', ''))}
            gbp.update(turn.values())
            a, b = turn[ends[-1]], turn[ends[0]]
            derived_gbp.add(abs(a - b)); derived_pct.add(abs(a - b) / b * 100)
    for num in ['GrossProfitLoss', 'OperatingProfitLoss', 'ProfitLossOnOrdinaryActivitiesBeforeTax', 'ProfitLoss',
                'AdministrativeExpenses', 'CostSales']:
        for p, v in series(num).items():
            if turn.get(p): derived_pct.add(v / turn[p] * 100)
    gp = {}
    m = re.search(r'Gross profit\s+(\d{1,3}(?:,\d{3})+)\s+(\d{1,3}(?:,\d{3})+)', doc['text'])
    if m and len(turn) == 2:
        ends = sorted(turn)
        derived_pct.add(float(m.group(1).replace(',', '')) / turn[ends[-1]] * 100)
        derived_pct.add(float(m.group(2).replace(',', '')) / turn[ends[0]] * 100)
    return gbp, pct, derived_gbp, derived_pct


def close(v, pool, dec, kind, scale=1, pct_floor=0.05):
    # tolerance = half of the last digit the memo shows (45.4m -> +/-0.05m; 35% -> +/-0.5)
    tol = 0.5 * 10 ** -dec * scale
    if kind == 'pct':
        tol = max(tol, pct_floor)
    return any(abs(v - x) <= tol + 1e-9 for x in pool)


def check(run_path):
    r = json.loads(Path(run_path).read_text())
    doc = json.loads(Path(f"parsed/{r['crn']}.json").read_text())
    gbp, pct, dg, dp = source_numbers(doc)
    rows = []
    for si, sec in enumerate(r['memo']['sections']):
        for s in sec['sentences']:
            for n in parse_memo_numbers(s['text']):
                if n['kind'] == 'pct':
                    st = 'PRINTED' if close(n['value'], pct, n['dec'], 'pct') else 'DERIVED' if close(n['value'], dp, n['dec'], 'pct') else 'UNMATCHED'
                else:
                    st = 'PRINTED' if close(n['value'], gbp, n['dec'], 'gbp', n['scale']) else 'DERIVED' if close(n['value'], dg, n['dec'], 'gbp', n['scale']) else 'UNMATCHED'
                rows.append({'section': sec['heading'], 'sentence': s['text'], **n, 'status': st})
    return rows


if __name__ == '__main__':
    allrows = {}
    for p in sys.argv[1:]:
        rows = check(p)
        allrows[Path(p).name] = rows
        from collections import Counter
        print(Path(p).name, dict(Counter(x['status'] for x in rows)))
    Path('numbers_v2.json').write_text(json.dumps(allrows, indent=1))
