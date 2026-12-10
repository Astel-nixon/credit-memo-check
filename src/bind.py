"""Checker v2, number layer: bind each number in a memo sentence to the line item it talks about,
then check it against THAT item only (its level in either year, its change, its % change, or its margin).

Why: in v1 a wrong number often 'matched' some unrelated figure in the accounts. Example: a memo said
stock rose GBP 1.4m; stock actually rose GBP 1.0m, but 1.4m appears elsewhere in the accounts.
Binding to the item closes that gap. Numbers with no recognisable item fall back to 'exists anywhere'."""
import json, re, sys
from pathlib import Path
from check_v2 import parse_memo_numbers, source_numbers, close

ITEMS = [  # (keyword regex, tagged fact names, label for printed-row lookup in the accounts text)
    (r'gross margin', ['@GM'], None),
    (r'operating margin', ['@OM'], None),
    (r'ebitda margin|ebitda as a', ['@TEXT'], 'EBITDA'),
    (r'ebitda', ['@TEXT'], 'EBITDA'),
    (r'gross profit', ['GrossProfitLoss'], 'Gross profit'),
    (r'operating profit', ['OperatingProfitLoss'], 'Operating profit'),
    (r'profit before tax', ['ProfitLossOnOrdinaryActivitiesBeforeTax'], 'Profit before'),
    (r'net profit|profit after tax|profit for the (financial )?year', ['ProfitLoss', 'ProfitLossAttributableToOwnersParent'], 'Profit for the'),
    (r'administrative|admin|operating costs', ['AdministrativeExpenses'], 'Administrative expenses'),
    (r'interest', ['InterestPayableSimilarChargesFinanceCosts'], 'Interest payable'),
    (r'\btax', ['TaxTaxCreditOnProfitOrLossOnOrdinaryActivities'], 'Tax on profit'),
    (r'cost of sales', ['CostSales'], 'Cost of sales'),
    (r'\bexport|\busa\b|\beurope\b|\buk\b', ['@TEXT'], 'Analysis of turnover'),
    (r'turnover|revenue|sales', ['TurnoverRevenue', '@TURN'], 'Turnover'),
    (r'net current', ['NetCurrentAssetsLiabilities'], 'Net current'),
    (r'net assets', ['NetAssetsLiabilities', 'Equity'], 'Net assets'),
    (r'retained earnings', ['Equity'], 'Profit and loss account'),
    (r'tangible', ['PropertyPlantEquipment'], 'Tangible assets'),
    (r'creditor', ['Creditors'], 'Creditors'),
    (r'trade debtor|receivable', ['TradeDebtorsTradeReceivables'], 'Trade debtors'),
    (r'debtor', ['Debtors', 'TradeDebtorsTradeReceivables'], 'Debtors'),
    (r'stock|inventor', ['TotalInventories'], 'Stocks'),
    (r'overdraft', ['@TEXT'], 'overdraft'),
    (r'cash generated|cash flow from operations|from operations', ['NetCashGeneratedFromOperations'], 'Cash generated from operations'),
    (r'cash', ['CashBankOnHand', 'CashCashEquivalents', 'CashOnHand'], 'Cash'),
    (r'dividend', ['DividendsPaid', 'DividendsPaidClassifiedAsFinancingActivities'], 'ividend'),
    (r'capital expenditure|capex', ['TotalAdditionsIncludingFromBusinessCombinationsPropertyPlantEquipment', '@TEXT'], 'Additions'),
    (r'lease', ['FinanceLeaseLiabilitiesPresentValueTotal', '@TEXT'], 'finance lease'),
    (r'borrowing|loan|facilit|debt|matur', ['BankBorrowings', 'TotalBorrowings'], 'Bank loans'),
    (r'owed by|mh farms|related', ['@TEXT'], 'owed by'),
]


def item_values(doc, names, label, gbp_all):
    facts = doc['facts']
    cons = {f['name'] for f in facts if 'GroupCompanyDataDimension=Consolidated' in f['dims']}
    lv, ch, pc = set(), set(), set()
    per = {}
    for f in facts:
        if f['name'] in names:
            if f['name'] in cons and 'GroupCompanyDataDimension=Consolidated' not in f['dims']:
                continue
            key = tuple(d for d in f['dims'] if 'Consolidated' not in d)
            per.setdefault(key, {})[f['period'].split('..')[-1]] = abs(f['value'])
    for key, p in per.items():
        vals = [p[k] for k in sorted(p)]
        lv.update(vals)
        for i in range(len(vals)):
            for j in range(i + 1, len(vals)):
                a, b = vals[i], vals[j]
                ch.add(abs(b - a))
                if a: pc.add(abs(b - a) / a * 100)
    if label:   # rows printed in the accounts text: "<label> ... 1,234,567 1,111,111"
        for m in re.finditer(re.escape(label), doc['text'], re.I):
            nums = re.findall(r'\(?\s?(\d{1,3}(?:,\d{3})+|\d+\.\d+)\s?(m|k|%)?', doc['text'][m.end():m.end() + 120])
            vs = []
            for n, s in nums[:2]:   # the row's current and prior figures only
                v = float(n.replace(',', ''))
                v = v * {'m': 1e6, 'k': 1e3}.get(s, 1)
                vs.append((v, s == '%'))
            for v, isp in vs:
                (pc if isp else lv).add(v)
            money = [v for v, isp in vs if not isp]
            for i in range(len(money) - 1):
                a, b = money[i], money[i + 1]
                ch.add(abs(a - b))
                if b: pc.add(abs(a - b) / b * 100)
    return lv, ch, pc


def margins(doc, kind):
    out = set()
    t = doc['text']
    def row(label):
        m = re.search(label + r'\s+(?:\d{1,2}\s+)?(\d{1,3}(?:,\d{3})+)\s*\)?\s*\(?\s*(\d{1,3}(?:,\d{3})+)', t)
        return (float(m.group(1).replace(',', '')), float(m.group(2).replace(',', ''))) if m else None
    tr = row('Turnover')
    num = row('Gross profit') if kind == 'GM' else row('Operating profit')
    if tr and num:
        out |= {num[0] / tr[0] * 100, num[1] / tr[1] * 100, abs(num[0] / tr[0] - num[1] / tr[1]) * 100}
    return out


def check(run_path):
    r = json.loads(Path(run_path).read_text())
    doc = json.loads(Path(f"parsed/{r['crn']}.json").read_text())
    gbp, pct, dg, dp = source_numbers(doc)
    res = []
    for sec in r['memo']['sections']:
        for s in sec['sentences']:
            text = s['text'].split('**quote**')[0].replace('**', '')
            low = text.lower()
            flags = []
            sent_items = [it for it in ITEMS if re.search(it[0], low)]
            nums = parse_memo_numbers(text)
            for n in nums:
                pos = low.find(n['raw'].lower())
                end = pos + len(n['raw'])
                # nearest item keyword: before the number (ties -> the more specific item listed first),
                # or right after it ("a GBP 903k rise in administrative expenses")
                best, bdist = None, 1e9
                for it in ITEMS:
                    for m in re.finditer(it[0], low[max(0, pos - 90):pos]):
                        d = pos - (max(0, pos - 90) + m.end())
                        if d < bdist: best, bdist = it, d
                after = low[end:end + 45]
                for it in ITEMS:
                    m = re.search(it[0], after)
                    if m and m.start() <= 25 and m.start() <= bdist and not re.search(r'[\d(),;]', after[:m.start()]):
                        best, bdist = it, m.start() + 3
                def test(it, kw=''):
                    rx, names, label = it
                    mk = re.search(rx, low)
                    kw = kw or (text[mk.start():mk.end()] if mk else label or '')
                    if names[0] in ('@GM', '@OM'):
                        return close(n['value'], margins(doc, names[0][1:]), n['dec'], 'pct', 1, 0.15)
                    lv, ch, pc = item_values(doc, [x for x in names if not x.startswith('@')], label, gbp)
                    if '@TEXT' in names:
                        for lab in {label, kw}:
                            for mm in re.finditer(re.escape(lab), doc['text'], re.I):
                                for nn in re.findall(r'(\d{1,3}(?:,\d{3})+)', doc['text'][mm.end():mm.end() + 300])[:8]:
                                    lv.add(float(nn.replace(',', '')))
                    if '@TURN' in names or n['kind'] == 'pct':
                        lt, ct, pt = item_values(doc, [], 'Turnover', gbp)
                        if '@TURN' in names: lv |= lt; ch |= ct; pc |= pt
                        if n['kind'] == 'pct':   # margin of this item on turnover
                            pc |= {a / b * 100 for a in lv for b in lt if b > a > 0}
                    if n['kind'] == 'pct':
                        if close(n['value'], pc, n['dec'], 'pct', 1, 0.15): return True
                        return close(n['value'], {a / b * 100 for a in lv for b in lv if b and a < b}, n['dec'], 'pct', 1, 0.15)
                    return close(n['value'], lv | ch, n['dec'], 'gbp', n['scale'])
                if not best:
                    ok = close(n['value'], gbp | pct | dg | dp, n['dec'], n['kind'], n['scale'])
                    flags.append((n['raw'], 'UNBOUND_OK' if ok else 'UNMATCHED', None)); continue
                ok = test(best)
                if not ok and n['kind'] == 'pct' and close(n['value'], pct, n['dec'], 'pct'):
                    ok = True        # the company's own printed percentage (e.g. "circa 236%")
                if not ok:   # the item may be named just after, later in the same clause ("..., with finance lease obligations")
                    rest = low[end:]
                    ok = any(test(it) for it in ITEMS if it is not best and re.search(it[0], rest[:80]))
                flags.append((n['raw'], 'ITEM_OK' if ok else 'ITEM_MISMATCH', best[0]))
            res.append({'text': s['text'], 'flags': flags,
                        'number_flag': any(f[1] in ('ITEM_MISMATCH', 'UNMATCHED') for f in flags)})
    return res


if __name__ == '__main__':
    out = {}
    for p in sys.argv[1:]:
        out[Path(p).name] = check(p)
    Path('bind_v2.json').write_text(json.dumps(out, indent=1))
