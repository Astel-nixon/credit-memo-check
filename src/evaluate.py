"""Score both checkers against the hand review in review/sentence_review.csv.

    python3 src/bind.py results/ministral-3-14b/runs_*.json      # writes bind_v2.json
    python3 src/evaluate.py ministral-3-14b

A sentence is a caught error if the checker flagged it and the hand review says Error;
a false alarm if the checker flagged it and the hand review says Correct."""
import csv, json, sys
from pathlib import Path

model = sys.argv[1] if len(sys.argv) > 1 else 'ministral-3-14b'
CRN = {'Hilltop Food Group Limited': '09365028', 'Mansfield Pollard Group Limited': '12459574', 'Mash Direct Limited': 'NI049100'}
label = {}
for r in csv.DictReader(open('review/sentence_review.csv')):
    label[(CRN[r['company']], r['memo'], int(r['n']))] = r['my_review'] == 'Error'

bind = json.loads(Path('bind_v2.json').read_text())
v1 = {'caught': 0, 'false': 0}; v2 = {'caught': 0, 'false': 0}; n = errs = 0
for p in sorted(Path(f'results/{model}').glob('checked_*.json')):
    crn, _, run = p.stem[len('checked_'):].split('__')
    items = json.loads(p.read_text())['items']
    rows = bind[p.name.replace('checked_', 'runs_')]
    for i, it in enumerate(items):
        key = (crn, run, i + 1)
        if key not in label: continue
        e = label[key]; n += 1; errs += e
        f1 = it['risk'] == 'HIGH'; f2 = rows[i]['number_flag']
        v1['caught'] += f1 and e; v1['false'] += f1 and not e
        v2['caught'] += f2 and e; v2['false'] += f2 and not e
print(f'{n} sentences, {errs} wrong')
print('checker v1 (quote + number + same-model judge):', v1)
print('checker v2 (figures bound to line items):     ', v2)
