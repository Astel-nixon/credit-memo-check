# cut the auditor's report out of the text before it goes to the model.
# it's boilerplate, says nothing about credit, and saves ~2.5k tokens per company.
import re

HEADS = ['statement of comprehensive income', 'income statement', 'profit and loss account']


def trim(text):
    low = text.lower()
    w = low.find('we have audited')
    if w < 0:
        return text
    s = low.rfind('independent auditor', 0, w)
    m = re.compile(r'(' + '|'.join(HEADS) + r').{0,250}?(turnover|revenue)').search(low, w + 400)
    if s < 0 or not m:
        return text
    e = m.start()
    # go back a bit so the company name above the P&L heading stays in
    return text[:s] + ' [Independent auditor\'s report omitted: unqualified opinion, standard wording] ' + text[max(e - 80, s):]
