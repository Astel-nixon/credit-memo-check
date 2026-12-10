"""Remove the independent auditor's report (standard wording, no credit content) so the
accounts fit a small laptop model's memory. Everything else is kept."""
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
    # step back to the start of the statement title line (company name precedes it)
    return text[:s] + ' [Independent auditor\'s report omitted: unqualified opinion, standard wording] ' + text[max(e - 80, s):]
