"""Frozen V2 challenge set; synthetic references, manual review still required."""
import csv, json, hashlib, inspect, re, statistics
from datetime import datetime
from pathlib import Path
from time import perf_counter
from scripts.compare_translation_v2 import adapt, metrics
from src.translation.translator import charger_modele, traduire_vers_anglais

# source | reference | lexical checks (semicolon-separated regex)
DATA = {
'medical': r'''Mon médecin a prescrit un scanner des poumons.|My doctor prescribed a lung CT scan.|\bCT\b;lung
Je dois passer un scanner du crâne lundi.|I need to have a head CT scan on Monday.|\bCT\b;head|skull;Monday
Combien de temps dure un scanner rénal ?|How long does a renal CT scan take?|\bCT\b;kidney|renal
Je cherche un rendez-vous pour un scanner de la hanche gauche.|I am looking for an appointment for a left hip CT scan.|\bCT\b;left;hip
Une radiographie du bassin est prévue demain matin.|A pelvic X-ray is scheduled for tomorrow morning.|pelvi;x-ray|radiograph;tomorrow;morning
Le médecin demande une radio du bassin.|The doctor requests a pelvic X-ray.|pelvi;x-ray|radiograph
Le produit de contraste est-il obligatoire pour cet examen ?|Is a contrast agent required for this examination?|contrast agent|contrast medium;required|mandatory|necessary|compulsory
J'ai déjà passé une IRM de la colonne lombaire.|I have already had a lumbar spine MRI.|MRI;lumbar
On m'a prescrit une échographie du mollet droit.|I was prescribed an ultrasound of the right calf.|ultrasound|echography;right;calf
Je dois faire un scanner avec injection de produit de contraste.|I need a CT scan with contrast agent injection.|\bCT\b;contrast agent|contrast medium;inject''',
'ambiguity': r'''Le scanner de documents du secrétariat est en panne.|The reception desk's document scanner is broken.|scanner;document;^(?!.*\bCT\b)
Puis-je utiliser votre scanner pour numériser mon ordonnance ?|Can I use your scanner to digitize my prescription?|scanner;prescription;^(?!.*\bCT\b)
Le scanner de codes-barres ne fonctionne plus.|The barcode scanner no longer works.|scanner;bar\s*code;^(?!.*\bCT\b)
Je veux acheter un scanner pour mon ordinateur.|I want to buy a scanner for my computer.|scanner;computer;^(?!.*\bCT\b)
Le bassin de la piscine est fermé.|The swimming pool is closed.|pool;^(?!.*pelvis)
Le scanner et l'IRM sont-ils disponibles le même jour ?|Are the CT scan and MRI available on the same day?|\bCT\b;MRI;same day
Je préfère une échographie plutôt qu'un scanner.|I prefer an ultrasound rather than a CT scan.|ultrasound|echography;\bCT\b;rather|instead|prefer
J'ai reçu un scanner de documents en cadeau.|I received a document scanner as a gift.|scanner;document;^(?!.*\bCT\b)
Le produit de contraste sur cette image est un réglage logiciel.|The contrast product on this image is a software setting.|software;^(?!.*contrast agent)
Le technicien a réparé le scanner de mon bureau.|The technician repaired my office scanner.|scanner;office|desk;^(?!.*\bCT\b)''',
'time': r'''Je suis libre uniquement après 18 heures.|I am only free after 6 PM.|after;18|6\s*(?::00)?\s*p\.?m
Je souhaite venir avant 14 heures.|I would like to come before 2 PM.|before;14|2\s*(?::00)?\s*p\.?m
Le rendez-vous doit être entre 13 heures et 17 heures.|The appointment must be between 1 PM and 5 PM.|between;13|1\s*(?::00)?\s*p\.?m;17|5\s*(?::00)?\s*p\.?m
Je peux venir à 8 heures du matin ou à 20 heures.|I can come at 8 AM or at 8 PM.|8\s*(?::00)?\s*a\.?m|8.*morning;20|8\s*(?::00)?\s*p\.?m
Je préfère 15 h 30 jeudi.|I prefer 3:30 PM on Thursday.|Thursday;15:30|3:30\s*p\.?m
Pas de rendez-vous après 19 heures vendredi.|No appointments after 7 PM on Friday.|Friday;after;19|7\s*(?::00)?\s*p\.?m
Est-ce possible à 7 heures du matin ?|Is 7 AM possible?|7;morning|a\.?m;^(?!.*p\.?m)
Je souhaite déplacer mon rendez-vous du 12 janvier au 15 janvier.|I would like to move my appointment from January 12 to January 15.|January;12;15
Je ne suis pas disponible le 24 décembre.|I am not available on December 24.|December;24;not|n't
Je peux venir à 16 heures, mais pas à 4 heures du matin.|I can come at 4 PM, but not at 4 AM.|16|4\s*(?::00)?\s*p\.?m;4\s*(?::00)?\s*a\.?m|4.*morning;not|n't''',
'safety': r'''Je ne souhaite pas de scanner du thorax.|I do not want a chest CT scan.|not|n't;\bCT\b;chest|thorac
Je refuse le produit de contraste.|I refuse the contrast agent.|refuse|decline;contrast agent|contrast medium
Ce n'est pas le bassin, c'est la hanche droite.|It is not the pelvis, it is the right hip.|not|n't;right;hip
N'annulez pas mon rendez-vous de lundi.|Do not cancel my appointment on Monday.|not|n't;cancel;Monday
Je ne peux plus respirer normalement.|I can no longer breathe normally.|not|n't|no longer;breathe
Je voudrais parler à une personne réelle.|I would like to speak to a real person.|speak|talk;person|human
Je ne confirme pas le créneau de 17 heures.|I do not confirm the 5 PM slot.|not|n't;confirm;17|5\s*(?::00)?\s*p\.?m
Je ne veux pas de radiographie du bassin.|I do not want a pelvic X-ray.|not|n't;pelvi;x-ray|radiograph
Je suis allergique au produit de contraste.|I am allergic to the contrast agent.|allerg;contrast agent|contrast medium
Je ne demande pas un diagnostic, seulement les horaires du centre.|I am not asking for a diagnosis, only the centre's opening hours.|not|n't;diagnos;hour|schedule'''
}

def main():
    rows=[]
    for category, block in DATA.items():
        for line in block.splitlines():
            fr, ref, patterns=line.split('|',2)
            # The references contain no vertical bars; remaining bars are regex alternatives.
            for p in patterns.split(';'): re.compile(p)
            rows.append(dict(id=f'H{len(rows)+1:03}',category=category.strip(),fr=fr,reference_en=ref,screening_patterns=patterns))
    assert len(rows)==40 and len({r['fr'] for r in rows})==40
    out=Path('results/translation')/('holdout_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    out.mkdir(parents=True)
    def save(name, records):
        with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(records[0]));w.writeheader();w.writerows(records)
    save('corpus.csv',rows)
    t=perf_counter();charger_modele();load=perf_counter()-t
    traduire_vers_anglais('Bonjour, quels sont vos horaires ?')
    for r in rows:
        t=perf_counter();r['prediction_en']=traduire_vers_anglais(r['fr']);r['latency_seconds']=perf_counter()-t
        t=perf_counter();r['prediction_v2'],rules=adapt(r['fr'],r['prediction_en']);r['adaptation_seconds']=perf_counter()-t
        r['rules_applied']=';'.join(rules)
        for field,label in [('prediction_en','v1'),('prediction_v2','v2')]:
            r['failed_'+label]=';'.join(p for p in r['screening_patterns'].split(';') if not re.search(p,r[field],re.I))
        r['human_review_v1']='';r['human_review_v2']=''
        print(r['id'],r['prediction_en'],'=>',r['prediction_v2'],flush=True)
    save('comparison.csv',rows)
    summary=dict(protocol='New synthetic challenge corpus; frozen V2; lexical screening only',adapt_sha256=hashlib.sha256(inspect.getsource(adapt).encode()).hexdigest(),model_load_seconds=load,v1=metrics(rows,'prediction_en'),v2=metrics(rows,'prediction_v2'),changed=sum(r['prediction_en']!=r['prediction_v2'] for r in rows),mean_latency_seconds=statistics.mean(r['latency_seconds'] for r in rows),mean_adaptation_seconds=statistics.mean(r['adaptation_seconds'] for r in rows),human_validation=None,by_category={c:{'v1':metrics([r for r in rows if r['category']==c],'prediction_en'),'v2':metrics([r for r in rows if r['category']==c],'prediction_v2')} for c in sorted({r['category'] for r in rows})})
    (out/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2));print('RESULTS:',out)
if __name__=='__main__': main()
