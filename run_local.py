# runs the whole thing for one model: 2 memos per company, checker v1, coverage, then zips it up.
#   python3 run_local.py ministral-3:14b
# needs ollama running with the model pulled. finished drafts are skipped so it's safe to re-run
# (Kaggle kept killing my sessions).
import json, os, subprocess, sys, time, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
os.environ.setdefault('MODEL_BACKEND', 'ollama')
sys.path.insert(0, str(ROOT / 'src'))

import requests

model = sys.argv[1] if len(sys.argv) > 1 else 'ministral-3:3b'
os.environ['JUDGE_MODEL'] = model
safe = model.replace(':', '-').replace('/', '-')

try:
    tags = requests.get('http://localhost:11434/api/tags', timeout=5).json()
except Exception:
    sys.exit('ollama not running? start it with: ollama serve')
if not any(m['name'] == model or m['name'] == model + ':latest' for m in tags.get('models', [])):
    sys.exit(f'model not pulled yet: ollama pull {model}')

from draft import draft
from check import run as check_run
from coverage import grade

Path('runs').mkdir(exist_ok=True)
t0 = time.time()
for crn in ['09365028', '12459574', 'NI049100']:
    doc = json.loads(Path(f'parsed/{crn}.json').read_text())
    for run in ['1', '2']:
        out = Path(f'runs/{crn}__{safe}__{run}.json')
        if out.exists():
            print('skip', out.name); continue
        print(f'drafting {doc["entity"]} run {run} ...', flush=True)
        memo, usage = draft(model, doc['entity'], doc['text'])
        out.write_text(json.dumps({'model': model, 'crn': crn, 'usage': usage, 'memo': memo}, indent=1))
        print('  done', usage, flush=True)

cov = {}
for p in sorted(Path('runs').glob(f'*__{safe}__*.json')):
    print('checking', p.name, flush=True)
    check_run(str(p))
    cov[p.name] = grade(str(p))
Path(f'coverage_{safe}.json').write_text(json.dumps(cov, indent=1))

zp = ROOT / f'results_{safe}.zip'
with zipfile.ZipFile(zp, 'w', zipfile.ZIP_DEFLATED) as z:
    for p in list(Path('runs').glob(f'*__{safe}__*.json')) + list(Path('checked').glob(f'*__{safe}__*.json')):
        z.write(p)
    z.write(f'coverage_{safe}.json')
    z.writestr('machine.txt', subprocess.run(['uname', '-a'], capture_output=True, text=True).stdout
               + f'\nollama models: {[m["name"] for m in tags["models"]]}\nminutes: {(time.time()-t0)/60:.1f}\n')
print(f'\ndone in {(time.time()-t0)/60:.0f} min -> {zp}')
