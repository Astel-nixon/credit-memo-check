# score the checkers against my hand labels
#   python3 src/bind.py results/ministral-3-14b/runs_*.json
#   python3 src/evaluate.py ministral-3-14b review/sentence_review.csv
#   python3 src/bind.py results/mistral-small3.2-24b/runs_*.json
#   python3 src/evaluate.py mistral-small3.2-24b review/sentence_review_24b.csv
# caught = flagged + I marked it Error, false alarm = flagged + I marked it Correct
# v1 only scored if the checked_ files exist (the 24B judge step crashed on Kaggle, so only v2 for that one)
import csv, json, sys
from pathlib import Path

model = sys.argv[1] if len(sys.argv) > 1 else 'ministral-3-14b'
review = sys.argv[2] if len(sys.argv) > 2 else 'review/sentence_review.csv'
CRN = {'Hilltop Food Group Limited': '09365028', 'Mansfield Pollard Group Limited': '12459574', 'Mash Direct Limited': 'NI049100'}
label = {(CRN[r['company']], r['memo'], int(r['n'])): r['my_review'] == 'Error' for r in csv.DictReader(open(review))}

bind = json.loads(Path('bind_v2.json').read_text())
v1 = {'caught': 0, 'false': 0}; v2 = {'caught': 0, 'false': 0}; n = errs = 0; have_v1 = False
for p in sorted(Path(f'results/{model}').glob('runs_*.json')):
    crn, _, run = p.stem[len('runs_'):].split('__')
    rows = bind[p.name]
    chk = p.with_name(p.name.replace('runs_', 'checked_'))
    items = json.loads(chk.read_text())['items'] if chk.exists() else None
    have_v1 |= items is not None
    for i, row in enumerate(rows):
        e = label[(crn, run, i + 1)]; n += 1; errs += e
        if items:
            f1 = items[i]['risk'] == 'HIGH'
            v1['caught'] += f1 and e; v1['false'] += f1 and not e
        f2 = row['number_flag']
        v2['caught'] += f2 and e; v2['false'] += f2 and not e
print(f'{model}: {n} sentences, {errs} wrong')
if have_v1: print('checker v1 (quote + number + same-model judge):', v1)
print('checker v2 (figures bound to line items):     ', v2)
