"""Offline development experiment on cached predictions; no production changes."""
import argparse, csv, json, re, unicodedata, statistics
from pathlib import Path
from datetime import datetime
from time import perf_counter


def norm(s):
    return ''.join(c for c in unicodedata.normalize('NFD', s.lower()) if unicodedata.category(c) != 'Mn')


def adapt_v3(fr, en):
    f = norm(fr)
    out = en
    rules = []
    def apply(pattern, replacement, label):
        nonlocal out
        new = re.sub(pattern, replacement, out, flags=re.I)
        if new != out:
            out = new
            rules.append(label)
    nonmedical = re.search(r'\b(?:documents?|codes?[ -]barres?|ordinateur|informatique|logiciel|numeris\w*|imprimante|bureau|cadeau|acheter|repar\w*|pixels?)\b', f)
    medical = re.search(r'\b(?:poumons?|pulmonaire|crane|cranien\w*|renal\w*|reins?|hanche|abdomin\w*|foie|sinus|thorax|thorac\w*|rachis|cervical\w*|cheville|genou|epaule|bassin|pelvi\w*|cerveau|cerebral\w*|lombair\w*|medecin|prescri\w*|examen|injection|irm|echograph\w*|radiograph\w*)\b', f)
    if not nonmedical and medical and len(re.findall(r'\bscanner\b', f)) == 1 and not re.search(r'\b(?:CT|computed tomography)\b', out, re.I) and len(re.findall(r'\b(?:scanner|scan)\b', out, re.I)) == 1:
        # In multi-modality sentences only replace the explicit noun scanner, not generic scan.
        competing = re.search(r'\b(?:irm|echograph\w*|radiograph\w*|mammograph\w*)\b', f)
        if not competing:
            apply(r'\b(?:scanner|scan)\b', 'CT scan', 'CT_MEDICAL_CONTEXT')
        else:
            apply(r'\bscanner\b', 'CT scan', 'CT_EXPLICIT_NOUN')
    if re.search(r'\b(?:radiographie|radio)\s+du\s+bassin\b', f) and not re.search(r'\b(?:piscine|aquatique)\b', f):
        apply(r'\b(x[ -]?rays?|radiographs?)\s+(?:of|from)\s+the\s+(?:pool|basin)\b', r'\1 of the pelvis', 'PELVIS_CONTEXT')
        apply(r'\bpelvis radio\b', 'pelvic X-ray', 'PELVIS_RADIO')
    if re.search(r'\bproduit\s+de\s+contraste\b', f) and not nonmedical and re.search(r'\b(?:examen|injection|inject\w*|allerg\w*|refus\w*|scanner|irm|medical\w*|necessaire|obligatoire)\b', f):
        apply(r'\bcontrast product\b', 'contrast agent', 'CONTRAST_MEDICAL_CONTEXT')
    # Only one source clock and one output clock; no existing qualifier or other clock language.
    clocks = re.findall(r'\b(\d{1,2})\s*(?:heures?\b|h\b)(?:\s*(\d{2})\b)?', f)
    if len(clocks) == 1:
        h, m = int(clocks[0][0]), int(clocks[0][1] or 0)
        if 13 <= h <= 23 and 0 <= m <= 59 and len(re.findall(r'\b\d{1,2}:\d{2}\b', out)) == 1 and not re.search(r'\b(?:[ap]\.?\s*m\.?|morning|afternoon|evening|night|noon|midnight|o[’\']clock)\b', out, re.I):
            apply(rf'\b{h-12}:{m:02d}\b', f'{h-12}:{m:02d} PM', 'PM_SINGLE_CLOCK')
    return out, rules


def selftest():
    cases = [
        ('Le scanner de documents est en panne.', 'The document scanner is broken.', 'The document scanner is broken.'),
        ('Le scanner de codes-barres est cassé.', 'The barcode scanner is broken.', 'The barcode scanner is broken.'),
        ('Un scanner pour mon ordinateur.', 'A scanner for my computer.', 'A scanner for my computer.'),
        ('Le produit de contraste est un réglage logiciel.', 'The contrast product is a software setting.', 'The contrast product is a software setting.'),
        ('Un scanner du thorax.', 'A chest scan.', 'A chest CT scan.'),
        ('Le scanner et l’IRM.', 'The scanner and MRI.', 'The CT scan and MRI.'),
        ('Une radiographie du bassin.', 'A radiograph of the basin.', 'A radiograph of the pelvis.'),
        ('Une radio du bassin.', 'A pelvis radio.', 'A pelvic X-ray.'),
        ('Je ne veux pas de radiographie du bassin.', "I don't want x-rays from the pool.", "I don't want x-rays of the pelvis."),
        ('Après 18 heures.', 'After 6:00.', 'After 6:00 PM.'),
        ('Je préfère 15 h 30 jeudi.', 'I prefer 3:30 on Thursday.', 'I prefer 3:30 PM on Thursday.'),
        ('À 16 heures, mais pas à 4 heures du matin.', 'At 4:00, but not at 4:00 in the morning.', 'At 4:00, but not at 4:00 in the morning.'),
        ('Avant 14 heures.', 'Before 2 p.m.', 'Before 2 p.m.'),
        ('Je refuse le produit de contraste.', 'I refuse the contrast product.', 'I refuse the contrast agent.'),
    ]
    for fr,en,expected in cases:
        actual,_=adapt_v3(fr,en)
        assert actual==expected,(fr,actual,expected)
    print(f'{len(cases)}/{len(cases)} rule tests passed')


def main():
    p=argparse.ArgumentParser();p.add_argument('--baseline',type=Path);p.add_argument('--self-test',action='store_true');a=p.parse_args()
    selftest()
    if a.self_test:return
    if not a.baseline:p.error('--baseline is required')
    from scripts.compare_translation_v2 import adapt, metrics
    with a.baseline.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    if not rows or any(not r.get('prediction_en') or r.get('error') for r in rows):raise ValueError('Invalid baseline')
    for r in rows:
        original=r['prediction_en']
        v2,_=adapt(r['fr'],original)
        if r.get('prediction_v2') and r['prediction_v2']!=v2:raise ValueError('V2 differs from saved prediction: '+r['id'])
        r['prediction_v2']=v2
        t=perf_counter();r['prediction_v3'],rules=adapt_v3(r['fr'],original);r['adaptation_v3_seconds']=perf_counter()-t
        r['rules_v3']=';'.join(rules);r['human_review_v3']=''
        r['failed_v3']=';'.join(x for x in r['screening_patterns'].split(';') if x and not re.search(x,r['prediction_v3'],re.I))
        if v2!=r['prediction_v3']:print(r['id'], 'V2:',v2,'| V3:',r['prediction_v3'])
    fields={'v1':'prediction_en','v2':'prediction_v2','v3':'prediction_v3'}
    summary={'protocol':'Offline development comparison; corpus previously observed, not independent validation.',**{k:metrics(rows,v) for k,v in fields.items()},'mean_adaptation_v3_seconds':statistics.mean(r['adaptation_v3_seconds'] for r in rows),'human_validation':None,'by_category':{c:{k:metrics([r for r in rows if r['category']==c],v) for k,v in fields.items()} for c in sorted({r['category'] for r in rows})}}
    out=Path('results/translation')/('comparison_v3_dev_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));out.mkdir(parents=True)
    with (out/'comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    (out/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8');print(json.dumps(summary,indent=2));print('RESULTS:',out)

if __name__=='__main__':main()
