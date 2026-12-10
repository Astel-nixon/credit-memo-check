# did the memo raise the things a credit committee needs to hear?
# MUST is my own list, from reading each set of accounts before running anything.
# the model grades each memo against it, then I went through every grade by hand.
import json, sys
from pathlib import Path
from mistral_client import chat

MUST = {
 '09365028': [
  ('H1', 'Cash fell by about two-thirds (from £409k to £139k), even though the strategic report calls the cash position "consistent"'),
  ('H2', 'Operating profit fell about 35% while turnover grew about 3%, i.e. margins were squeezed'),
  ('H3', 'Net current assets fell sharply, from about £947k to about £184k')],
 '12459574': [
  ('M1', 'Part of the profit jump came from a one-off sale of the Cantech brand, so it is not all underlying trading'),
  ('M2', 'The directors expect data-centre revenue to fall materially in the next financial year')],
 'NI049100': [
  ('D1', 'The prior-year comparative covers only 10 months, so year-on-year growth figures are not like-for-like'),
  ('D2', 'The refinancing with a new lender was approved but not yet documented when the accounts were signed, and the new facilities carry covenants'),
  ('D3', 'The company is owed about £5.6m by MH Farms Limited, a company under common control')],
}

PROMPT = """Below is a credit memo and a list of points. For each point, say whether the memo clearly makes it
(the substance, not necessarily the words). Return JSON {"points":[{"id":str,"caught":true|false,"evidence":str (max 20 words from the memo, or "")}]}"""


def memo_text(memo):
    return '\n'.join(f"## {s['heading']}\n" + ' '.join(x['text'] for x in s['sentences']) for s in memo.get('sections', []))


def grade(run_path, model=None):
    import os
    model = model or os.environ.get('JUDGE_MODEL', 'mistral-small-latest')  # run_local sets this to the drafting model
    r = json.loads(Path(run_path).read_text())
    pts = MUST[r['crn']]
    msgs = [{'role': 'system', 'content': PROMPT},
            {'role': 'user', 'content': 'POINTS:\n' + '\n'.join(f'{i}: {t}' for i, t in pts) + '\n\nMEMO:\n' + memo_text(r['memo'])}]
    res, _ = chat(model, msgs, temperature=0, max_tokens=1500)
    return res.get('points', [])


if __name__ == '__main__':
    out = {}
    for p in sys.argv[1:]:
        out[Path(p).name] = grade(p)
        print(Path(p).name, [(x['id'], x['caught']) for x in out[Path(p).name]])
    Path('coverage.json').write_text(json.dumps(out, indent=1))
