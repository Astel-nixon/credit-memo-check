# Credit review drafts, checked line by line

Can an open-weight Mistral model draft the annual credit review a lender writes on a small UK company, and can the figures in that draft be checked automatically before an analyst reads it?

I took the filed accounts of three real UK companies from Companies House, had the model write two annual-review memos for each, and checked all 119 sentences against the accounts by hand. Then I scored two automatic checkers against my hand review.

This is the test behind the credit-review pilot I sketched for a UK lender. It's independent work from public filings; none of these companies or lenders are involved.

## Results (Ministral 3 14B, open weights)

| | |
|---|---|
| Risk points a credit analyst must catch (my list of 8) | **8 of 8**, in both runs |
| Sentences with a wrong figure or misread fact | **17 of 119** (14%) |
| Quotes given as word-for-word that aren't in the accounts | about 17 (the figures inside were right) |
| Time per memo on a free Kaggle T4 | 3 to 6½ minutes |

| Checker | Wrong sentences flagged (of 17) | False alarms (of 102 correct) |
|---|---|---|
| v1: quote match, number match, same model as judge | 17 | 48 |
| v2: each figure bound to its line item in the tagged accounts | 12 | 1 |

v1 catches everything but buries the analyst in alarms. v2 is quiet and precise on figures, but missed five: two misread meanings (a £5.6m balance owed by a related company called "trade debtors"; a guarantee described as covering a balance it doesn't cover) and three figures that happened to match a different line. So figures go to the checker and meaning goes to the analyst.

The full sentence-by-sentence review, with what's wrong in each error, is in [`review/sentence_review.csv`](review/sentence_review.csv).

## What I'd change in the model's output (notes for the model team)

- **Cite by position, not by retyping.** The model invents "verbatim" quotes with correct numbers inside. Citations should point to a location in the source.
- **Fixed units.** The same figure came back as £5.7m, GBP_5.7m and GBP 5.7 million. A schema with a unit field avoids it.
- **Don't trust the model's own list of its numbers.** It left out the ones it got wrong. v2 reads the numbers from the memo text instead.
- **Arithmetic in code.** Margins and changes are recomputed from the tagged facts, never taken from the model.
- **Long outputs truncate.** Drafting section by section is safer than one 7,000-token JSON.

## The companies

| Company | CRN | Year end | Why it's a useful test |
|---|---|---|---|
| Hilltop Food Group | 09365028 | 31 Aug 2025 | Cash fell about two-thirds while the report calls it consistent; profit down while sales rose |
| Mansfield Pollard Group | 12459574 | 31 Jul 2025 | Profit jump partly from a one-off brand sale; data-centre revenue expected to fall |
| Mash Direct | NI049100 | 31 Dec 2025 | Prior period is 10 months; £5.6m owed by a company under common control; refinancing not yet documented |

Accounts are the iXBRL files filed at Companies House, in `data/accounts/`.

## How it works

1. `src/parse_ixbrl.py` reads the iXBRL accounts into tagged facts (with periods and group/company dimension) and plain text.
2. `src/draft.py` asks the model for a JSON memo: seven sections, each sentence with a supporting quote and the numbers it uses.
3. `src/check.py` (v1) fuzzy-matches each quote, matches numbers against the facts, and asks the same model whether the sentence is supported.
4. `src/bind.py` (v2) reads every number from the sentence text, binds it to the nearest line item ("operating profit", "trade debtors"...) and compares it with that item only: either year, the change, the % change, or a margin computed in code. Group figures win over parent-company figures.
5. `src/coverage.py` checks whether each must-catch risk point appears in the memo.
6. `src/evaluate.py` scores both checkers against the hand review.

## Run it

Needs a GPU with about 16 GB, or a free Kaggle notebook (`notebooks/kaggle_run.ipynb`; it's set to Mistral Small 3.2 24B, change the model name in the last two code cells for another one).

```
pip install -r requirements.txt
ollama pull ministral-3:14b
python3 run_local.py ministral-3:14b                      # drafts 6 memos, runs v1 and coverage
python3 src/bind.py runs/*.json                           # checker v2
```

To reproduce the scores from the saved results without a GPU:

```
python3 src/bind.py results/ministral-3-14b/runs_*.json
python3 src/evaluate.py ministral-3-14b
```

## Limits

- Three companies and six memos. Enough to see the failure types, not to estimate a rate with confidence.
- One reviewer (me). The labels are in the CSV so anyone can disagree with a specific one.
- The must-catch list is my own judgement of what a credit analyst would need to see.
- Small-company accounts only. Larger groups with more notes may behave differently.

Astel Nixon · astelnixon@gmail.com
