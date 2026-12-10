# Companies House iXBRL -> {entity, facts, text}
# facts = every tagged number with its period and dimensions (group vs company etc), used as ground truth
# text  = what you'd read on the page, this is what the model gets
# small-company filings still use the 2008 inline XBRL namespace, so try both
#
#   python3 src/parse_ixbrl.py data/accounts parsed
import json, re, sys
from pathlib import Path
from lxml import etree

IX_NS = ['http://www.xbrl.org/2013/inlineXBRL', 'http://www.xbrl.org/2008/inlineXBRL']
XBRLI = 'http://www.xbrl.org/2003/instance'
XBRLDI = 'http://xbrl.org/2006/xbrldi'


def to_num(el):
    txt = ''.join(el.itertext()).strip().replace(',', '')
    digits = re.sub(r'[^0-9.]', '', txt)
    v = float(digits) if digits not in ('', '.') else 0.0
    v *= 10 ** int(el.get('scale', '0'))
    return -v if el.get('sign') == '-' else v


def parse(path):
    root = etree.parse(str(path), etree.XMLParser(huge_tree=True, recover=True)).getroot()
    ix = next(ns for ns in IX_NS if root.find('.//{%s}nonFraction' % ns) is not None or root.find('.//{%s}header' % ns) is not None)
    ctx = {}
    for c in root.iter('{%s}context' % XBRLI):
        p = c.find('{%s}period' % XBRLI)
        inst = p.find('{%s}instant' % XBRLI)
        period = inst.text.strip() if inst is not None else \
            f"{p.find('{%s}startDate' % XBRLI).text.strip()}..{p.find('{%s}endDate' % XBRLI).text.strip()}"
        dims = [m.get('dimension').split(':')[-1] + '=' + (m.text or '').strip().split(':')[-1]
                for m in c.iter('{%s}explicitMember' % XBRLDI)]
        ctx[c.get('id')] = (period, dims)
    facts = []
    for el in root.iter('{%s}nonFraction' % ix):
        period, dims = ctx.get(el.get('contextRef'), ('?', []))
        facts.append({'name': el.get('name').split(':')[-1], 'value': to_num(el), 'period': period, 'dims': dims})
    ent = None
    for el in root.iter('{%s}nonNumeric' % ix):
        if el.get('name', '').endswith('EntityCurrentLegalOrRegisteredName'):
            ent = ' '.join(''.join(el.itertext()).split()); break
    # drop the hidden ix:header block, otherwise all the tag metadata ends up in the text
    for h in root.iter('{%s}header' % ix):
        h.getparent().remove(h)
    for s in root.iter('{http://www.w3.org/1999/xhtml}style'):
        s.text = ''
    body = root.find('{http://www.w3.org/1999/xhtml}body')
    text = ' '.join(' '.join(body.itertext()).split())
    return {'entity': ent or path.stem, 'facts': facts, 'text': text}


if __name__ == '__main__':
    out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
    for f in sorted(Path(sys.argv[1]).glob('*.xhtml')):
        d = parse(f)
        crn = f.name.split('_')[0]   # files are named <crn>_aa_<date>.xhtml
        (out / f'{crn}.json').write_text(json.dumps(d, indent=1))
        print(crn, d['entity'], 'chars', len(d['text']), 'facts', len(d['facts']))
