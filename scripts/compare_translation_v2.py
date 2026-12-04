"""Offline development experiment; no changes to production translator or SQLite."""
import argparse
import csv
import json
import re
from pathlib import Path
from datetime import datetime
from time import perf_counter
from sacrebleu.metrics import BLEU, CHRF


def adapt(fr, en):
    out = en
    rules = []
    def apply(pattern, replacement, label):
        nonlocal out
        updated = re.sub(pattern, replacement, out, flags=re.I)
        if updated != out:
            rules.append(label)
            out = updated
    # Conservative: a single explicit CT modality, no competing imaging modality.
    if (len(re.findall(r'\bscanner\b', fr, re.I)) == 1
        and not re.search(r'\b(?:IRM|radiograph\w*|échograph\w*|echograph\w*|mammograph\w*)\b', fr, re.I)
        and not re.search(r'\b(?:CT|computed tomography)\b', out, re.I)
        and len(re.findall(r'\b(?:scanner|scan)\b', out, re.I)) == 1):
        apply(r'\b(?:scanner|scan)\b', 'CT scan', 'CT_MODALITY')
    if re.search(r'\bradiographie\s+du\s+bassin\b', fr, re.I):
        apply(r'\b(x[ -]?ray|radiograph)\s+of\s+the\s+pool\b', r'\1 of the pelvis', 'PELVIS')
    if re.search(r'\bproduit\s+de\s+contraste\b', fr, re.I):
        apply(r'\bcontrast product\b', 'contrast agent', 'CONTRAST')
    # Restore PM only when one unambiguous 24-hour source hour corresponds to output.
    hours = re.findall(r'\b(1[3-9]|2[0-3])\s*(?:heures?\b|h\b)', fr, re.I)
    if len(hours) == 1:
        hour = int(hours[0])-12
        apply(rf'\b{hour}:00\b(?!\s*(?:[ap]\.?\s*m\.?|in the afternoon|in the evening))', f'{hour}:00 PM', 'PM_EXPLICIT')
    return out, rules


def metrics(rows, field):
    predictions = [r[field] for r in rows]
    references = [[r['reference_en'] for r in rows]]
    bleu, chrf = BLEU(), CHRF()
    b, c = bleu.corpus_score(predictions, references), chrf.corpus_score(predictions, references)
    checks = [[bool(re.search(p, r[field], re.I)) for p in r['screening_patterns'].split(';') if p] for r in rows]
    return {'n':len(rows),'bleu':b.score,'chrf':c.score,'bleu_signature':str(bleu.get_signature()),'chrf_signature':str(chrf.get_signature()),'all_pass':sum(all(x) for x in checks),'checks_passed':sum(sum(x) for x in checks),'checks_total':sum(map(len, checks))}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--baseline', required=True, type=Path)
    args=parser.parse_args()
    with args.baseline.open(encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f))
    if not rows or any(r['error'] or not r['prediction_en'] for r in rows):
        raise ValueError('Baseline vide ou contenant des erreurs de traduction')
    for r in rows:
        t=perf_counter()
        r['prediction_v2'], rules=adapt(r['fr'],r['prediction_en'])
        r['adaptation_seconds']=perf_counter()-t
        r['rules_applied']=';'.join(rules)
        r['human_review_v2']=''
        if rules: print(r['id'],r['prediction_en'],'=>',r['prediction_v2'])
    summary={'protocol':'Offline postprocessing of identical cached V1 predictions. Development corpus, not independent test.', 'v1':metrics(rows,'prediction_en'),'v2':metrics(rows,'prediction_v2'),'changed':sum(r['prediction_en']!=r['prediction_v2'] for r in rows),'mean_adaptation_seconds':sum(r['adaptation_seconds'] for r in rows)/len(rows),'human_validation':None}
    out=Path('results/translation')/('comparison_dev_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    out.mkdir(parents=True)
    with (out/'comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    (out/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2));print('RESULTS:',out)

if __name__=='__main__': main()
