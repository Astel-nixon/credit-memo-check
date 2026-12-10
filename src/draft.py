# drafts an annual-review credit memo from one company's filed accounts.
# each sentence has to come with a quote from the accounts and a list of the numbers it uses,
# so the checkers have something to test against.
#
#   python3 src/draft.py ministral-3:14b 09365028 1
import json, sys
from pathlib import Path
from mistral_client import chat
from trim import trim

SYSTEM = """You are a credit analyst at a UK specialist lender preparing the annual review of an existing
working-capital facility (invoice finance / asset-based lending) for the company whose filed annual
accounts are provided. Write the memo a credit committee would read.

Sections, in this order: Business overview; Trading performance; Profitability; Balance sheet and liquidity;
Borrowings and security; Key risks; Points to raise with management.

Rules:
- Use only the accounts provided. Do not use outside knowledge.
- Keep it tight: 3 to 5 sentences per section.
- Each sentence must include "quote": an exact, verbatim passage (10-25 words) copied from the accounts that supports it.
- List every number in the sentence in "numbers". For each: "value" as a plain number in the unit shown
  (e.g. 45.4 for £45.4m with unit "GBP_m"; 20.5 for 20.5%), "unit" one of GBP, GBP_k, GBP_m, pct, x, count, days;
  "period_end" as YYYY-MM-DD; "calculated" true if you computed it, false if it is printed in the accounts;
  if calculated, "inputs" = the printed figures you used, each {"value": number in GBP, "period_end": "YYYY-MM-DD"},
  and "formula" e.g. "a/b", "(a-b)/b".
Return JSON: {"company": str, "sections": [{"heading": str, "sentences": [{"text": str, "quote": str, "numbers": [...]}]}]}"""


def draft(model, entity, text):
    msgs = [{'role': 'system', 'content': SYSTEM},
            {'role': 'user', 'content': f'Company: {entity}\n\nFILED ACCOUNTS (full text):\n{trim(text)}'}]
    # 6000 wasn't enough for the longer accounts, memos got cut off mid-JSON
    return chat(model, msgs, max_tokens=12000)


if __name__ == '__main__':
    model, crn, run = sys.argv[1], sys.argv[2], sys.argv[3]
    d = json.loads(Path(f'parsed/{crn}.json').read_text())
    memo, usage = draft(model, d['entity'], d['text'])
    out = Path('runs'); out.mkdir(exist_ok=True)
    (out / f"{crn}__{model.replace(':','-').replace('/','-')}__{run}.json").write_text(json.dumps({'model': model, 'crn': crn, 'usage': usage, 'memo': memo}, indent=1))
    n = sum(len(s['sentences']) for s in memo['sections'])
    print(crn, model, run, 'sentences', n, 'usage', usage)
