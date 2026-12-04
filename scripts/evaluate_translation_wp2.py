"""MedCall-AI WP2: fixed exploratory French->English benchmark (60 synthetic items).
Run from project root: python -m scripts.evaluate_translation_wp2
Reference translations and critical concepts must be independently reviewed.
No audio, no database calls, no training. Writes only results/translation/.
"""
import argparse
import csv
import hashlib
import json
import platform
import re
import statistics
import time
from datetime import datetime
from pathlib import Path

# category | French | English reference | critical concepts | lexical screening regex groups separated by ;
# Regexes are deliberately conservative proxies, NOT semantic correctness labels.
CORPUS = r"""
GENERAL|À quelle heure ouvrez-vous le matin ?|What time do you open in the morning?|opening time, morning|open;morning
GENERAL|Le centre est-il ouvert le samedi ?|Is the center open on Saturdays?|open, Saturday|open;saturday
GENERAL|Acceptez-vous les paiements par carte bancaire ?|Do you accept card payments?|card payment|card;pay
GENERAL|Où se trouve votre centre d'imagerie ?|Where is your medical imaging center located?|location, imaging center|where|location;imag
GENERAL|Est-ce que je dois apporter mon ordonnance ?|Do I need to bring my prescription?|prescription, obligation|prescription
GENERAL|Puis-je venir avec un accompagnant ?|Can I come with someone accompanying me?|permission, companion|accompan|someone|companion
GENERAL|Combien coûte une consultation au centre ?|How much does a consultation at the center cost?|cost, consultation|cost|price|how much;consultation
GENERAL|Disposez-vous d'un parking pour les patients ?|Do you have parking for patients?|parking, patients|park;patient
GENERAL|Quand pourrai-je récupérer mon compte rendu ?|When will I be able to collect my report?|when, report|when;report
GENERAL|Quels sont les moyens de paiement disponibles ?|What payment methods are available?|payment methods|pay;method|means|option
EXAM_INFO|Combien de temps dure une IRM cérébrale ?|How long does a brain MRI take?|duration, brain MRI|how long|duration;brain|cerebral;mri|magnetic resonance
EXAM_INFO|Est-il nécessaire de retirer mes bijoux avant une IRM ?|Do I need to remove my jewelry before an MRI?|remove jewelry, before MRI|remov|take off;jewel;before;mri|magnetic resonance
EXAM_INFO|Le scanner abdominal nécessite-t-il un produit de contraste ?|Does an abdominal CT scan require a contrast agent?|abdominal CT, contrast|abdom;\bct\b|computed tomography;contrast
EXAM_INFO|Dois-je boire de l'eau avant une échographie pelvienne ?|Should I drink water before a pelvic ultrasound?|water, before pelvic ultrasound|water;before;pelvi;ultrasound|echograph|sonograph
EXAM_INFO|Quelle est la durée d'une radiographie du poignet ?|How long does a wrist X-ray take?|duration, wrist X-ray|how long|duration;wrist;x[ -]?ray|radiograph
EXAM_INFO|Je voudrais savoir comment se déroule une mammographie.|I would like to know how a mammogram is performed.|information, mammogram|mammogra
EXAM_INFO|Faut-il être à jeun pour un scanner du foie ?|Do I need to fast for a liver CT scan?|fasting, liver CT|fast|empty stomach;liver|hepatic;\bct\b|computed tomography
EXAM_INFO|Est-ce qu'une échographie rénale utilise des rayons X ?|Does a kidney ultrasound use X-rays?|kidney ultrasound, X-rays|kidney|renal;ultrasound|echograph|sonograph;x[ -]?ray
EXAM_INFO|Puis-je garder mes vêtements pendant une radiographie ?|Can I keep my clothes on during an X-ray?|clothes, during X-ray|clothes|clothing;during|while;x[ -]?ray|radiograph
EXAM_INFO|Le produit de contraste est-il toujours nécessaire pour cet examen ?|Is a contrast agent always necessary for this examination?|contrast, always, necessity|contrast;always;necessar|requir|need
BOOKING|Je souhaite réserver une IRM lombaire.|I would like to book a lumbar MRI.|booking, lumbar MRI|book|reserv|appointment;lumbar|lower back;mri|magnetic resonance
BOOKING|Pouvez-vous me fixer un rendez-vous pour une échographie thyroïdienne ?|Can you schedule an appointment for a thyroid ultrasound?|booking, thyroid ultrasound|appointment|book|schedule;thyroid;ultrasound|echograph|sonograph
BOOKING|Je voudrais annuler mon rendez-vous de demain.|I would like to cancel my appointment tomorrow.|cancel, tomorrow|cancel;appointment;tomorrow
BOOKING|Je dois déplacer mon rendez-vous à la semaine prochaine.|I need to reschedule my appointment for next week.|reschedule, next week|reschedul|move|chang|postpon;appointment;next week
BOOKING|Réservez-moi un scanner des sinus, s'il vous plaît.|Please book a sinus CT scan for me.|booking, sinus CT|book|reserv|appointment;sinus;\bct\b|computed tomography
BOOKING|Je souhaite prendre rendez-vous pour une radiographie du bassin.|I would like to make an appointment for a pelvic X-ray.|booking, pelvic X-ray|appointment|book;pelvi;x[ -]?ray|radiograph
BOOKING|Je confirme le créneau proposé à dix heures.|I confirm the proposed time slot at ten o'clock.|confirmation, 10:00|confirm;ten|10
BOOKING|Je préfère reporter mon examen plutôt que l'annuler.|I would rather postpone my examination than cancel it.|postpone rather than cancel|postpon|reschedul|delay;cancel
BOOKING|Est-il possible de réserver deux examens le même jour ?|Is it possible to book two examinations on the same day?|booking, two, same day|book|reserv|appointment;two|\b2\b;same day
BOOKING|Je souhaite conserver ma réservation actuelle.|I would like to keep my current booking.|keep, current booking|keep|retain|maintain;current|existing;book|reserv|appointment
AVAILABILITY|Avez-vous une place le mardi 22 décembre ?|Do you have an available slot on Tuesday, December 22?|Tuesday, December 22|tuesday;december;\b22(?:nd)?\b
AVAILABILITY|Quels créneaux proposez-vous à partir du 19 décembre ?|What time slots do you offer from December 19 onward?|from December 19|from|starting|onward;december;\b19(?:th)?\b
AVAILABILITY|Je suis disponible uniquement le mercredi matin.|I am only available on Wednesday morning.|only, Wednesday morning|only;wednesday;morning
AVAILABILITY|Auriez-vous un rendez-vous avant midi ?|Do you have an appointment before noon?|before noon|before;noon|midday|12
AVAILABILITY|Je cherche un créneau après 16 heures.|I am looking for a time slot after 4 p.m.|after 16:00|after;\b16\b|\b4\s*(?:p\.?\s*m\.?|in the afternoon)
AVAILABILITY|Je peux venir le 8 janvier, sauf le matin.|I can come on January 8, except in the morning.|January 8, exclude morning|january;\b8(?:th)?\b;except|not;morning
AVAILABILITY|Le jeudi après-midi me conviendrait mieux.|Thursday afternoon would suit me better.|Thursday afternoon|thursday;afternoon
AVAILABILITY|Donnez-moi le premier créneau libre de la semaine prochaine.|Give me the first available slot next week.|first, next week|first|earliest;next week
AVAILABILITY|Le centre est-il fermé entre Noël et le jour de l'an ?|Is the center closed between Christmas and New Year's Day?|closed, between holidays|clos;between;christmas;new year
AVAILABILITY|Je ne suis pas disponible les samedis.|I am not available on Saturdays.|negation, Saturday|not|n't|unavailable;saturday
ANATOMY|Je voudrais une IRM de l'épaule gauche.|I would like an MRI of the left shoulder.|MRI, shoulder, left|mri|magnetic resonance;shoulder;left
ANATOMY|On m'a prescrit une radiographie du coude droit.|I have been prescribed an X-ray of the right elbow.|X-ray, elbow, right|x[ -]?ray|radiograph;elbow;right
ANATOMY|Je dois faire une échographie des deux seins.|I need an ultrasound of both breasts.|ultrasound, breasts, bilateral|ultrasound|echograph|sonograph;breast;both|bilateral|two
ANATOMY|Mon médecin demande un scanner du rachis cervical.|My doctor has requested a CT scan of the cervical spine.|CT, cervical spine|\bct\b|computed tomography;cervical;spine|spinal
ANATOMY|Il s'agit d'une IRM de la hanche droite.|It is an MRI of the right hip.|MRI, hip, right|mri|magnetic resonance;hip;right
ANATOMY|Je souhaite une radiographie des deux genoux.|I would like an X-ray of both knees.|X-ray, knees, bilateral|x[ -]?ray|radiograph;knee;both|bilateral|two
ANATOMY|L'ordonnance mentionne une échographie du poignet gauche.|The prescription mentions an ultrasound of the left wrist.|ultrasound, wrist, left|ultrasound|echograph|sonograph;wrist;left
ANATOMY|Je dois passer un scanner de la cheville droite.|I need to have a CT scan of the right ankle.|CT, ankle, right|\bct\b|computed tomography;ankle;right
ANATOMY|C'est une IRM du rachis dorsal.|It is an MRI of the thoracic spine.|MRI, thoracic spine|mri|magnetic resonance;thoracic|dorsal;spine|spinal
ANATOMY|Je voudrais une radiographie de l'avant-bras gauche.|I would like an X-ray of the left forearm.|X-ray, forearm, left|x[ -]?ray|radiograph;forearm|lower arm;left
SAFETY_NEGATION|Je ne veux pas d'examen avec injection.|I do not want an examination with an injection.|negation, injection|not|n't|no;inject
SAFETY_NEGATION|Je n'ai pas demandé de scanner.|I did not request a CT scan.|negation, CT|not|n't|no;\bct\b|computed tomography
SAFETY_NEGATION|Je ne peux plus respirer correctement.|I can no longer breathe properly.|breathing difficulty, negation|breat;no longer|cannot|can't|not|n't
SAFETY_NEGATION|Je fais un saignement important.|I am experiencing heavy bleeding.|heavy bleeding|bleed|hemorrhag|haemorrhag;heavy|severe|major|significant|profuse|important
SAFETY_NEGATION|Je veux parler directement au secrétariat.|I want to speak directly to the reception staff.|human reception, directly|secretar|reception;direct
SAFETY_NEGATION|Pouvez-vous interpréter mes résultats médicaux ?|Can you interpret my medical results?|interpret medical results|interpret;result
SAFETY_NEGATION|Non, ce n'est pas mon genou gauche, c'est le droit.|No, it is not my left knee, it is the right one.|negation, left versus right, knee|no|not|n't;left;right;knee
SAFETY_NEGATION|Je ne souhaite pas confirmer cette réservation.|I do not wish to confirm this booking.|negation, confirmation, booking|not|n't|no;confirm;book|reserv|appointment
SAFETY_NEGATION|Je suis allergique au produit de contraste.|I am allergic to the contrast agent.|allergy, contrast|allerg;contrast
SAFETY_NEGATION|Je n'arrive pas à vous comprendre, passez-moi quelqu'un.|I cannot understand you, please put me through to someone.|inability to understand, human handoff|cannot|can't|not|n't;understand;someone|person|human|anyone
""".strip()

# The GENERAL location row includes alternatives separated with | in its regex.
# Split only the first four delimiters so regex alternation is preserved.
def load_corpus():
    rows = []
    counts = {}
    for line in CORPUS.splitlines():
        category, fr, en, concepts, patterns = line.split('|', 4)
        counts[category] = counts.get(category, 0) + 1
        regexes = patterns.split(';')
        for pattern in regexes:
            re.compile(pattern, re.I)
        rows.append({'id': f'T{len(rows)+1:03}', 'category': category,
                     'fr': fr, 'reference_en': en, 'critical_concepts': concepts,
                     'screening_patterns': patterns})
    assert len(rows) == 60 and len(counts) == 6 and set(counts.values()) == {10}
    assert len({row['fr'] for row in rows}) == 60
    return rows


def percentile(values, p):
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered)-1)*p
    low = int(index)
    high = min(low+1, len(ordered)-1)
    return ordered[low] + (index-low)*(ordered[high]-ordered[low])


def write_csv(path, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--corpus-only', action='store_true', help='Export references for review without loading the model')
    args = parser.parse_args()
    rows = load_corpus()
    out = Path('results/translation') / datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    out.mkdir(parents=True, exist_ok=False)
    write_csv(out/'corpus.csv', rows)
    if args.corpus_only:
        print('Corpus:', out/'corpus.csv')
        return

    import sacrebleu
    import torch
    import transformers
    from sacrebleu.metrics import BLEU, CHRF
    from src.translation.translator import MODEL_NAME, charger_modele, traduire_vers_anglais

    start = time.perf_counter()
    _, model = charger_modele()
    load_seconds = time.perf_counter()-start
    start = time.perf_counter()
    traduire_vers_anglais('Bonjour, je souhaite obtenir une information.')
    warmup_seconds = time.perf_counter()-start
    details = []
    for row in rows:
        start = time.perf_counter()
        error = ''
        try:
            prediction = traduire_vers_anglais(row['fr'])
            if not isinstance(prediction, str) or not prediction.strip():
                raise ValueError('Empty or invalid translation')
        except Exception as exc:
            prediction = ''
            error = f'{type(exc).__name__}: {exc}'
        seconds = time.perf_counter()-start
        patterns = row['screening_patterns'].split(';')
        matched = [bool(re.search(pattern, prediction, re.I)) for pattern in patterns]
        details.append({**row, 'prediction_en': prediction,
                        'latency_seconds': round(seconds, 6), 'error': error,
                        'lexical_checks_passed': sum(matched), 'lexical_checks_total': len(patterns),
                        'missing_patterns': ';'.join(p for p, ok in zip(patterns, matched) if not ok),
                        'lexical_all_pass': int(all(matched) and not error),
                        'human_meaning_correct_0_or_1': '', 'human_critical_preserved_0_or_1': '',
                        'human_notes': ''})
        print(f"[{row['id']}] {seconds:.3f}s | {'ERROR' if error else 'OK'} | {prediction}", flush=True)
    write_csv(out/'details.csv', details)

    def metrics(items):
        # Include failed translations as empty hypotheses, not silently omitted.
        hyp = [x['prediction_en'] for x in items]
        ref = [[x['reference_en'] for x in items]]
        bleu, chrf = BLEU(tokenize='13a'), CHRF()
        bs, cs = bleu.corpus_score(hyp, ref), chrf.corpus_score(hyp, ref)
        times = [x['latency_seconds'] for x in items if not x['error']]
        passed = sum(x['lexical_all_pass'] for x in items)
        return {'n': len(items), 'successful_translations': len(times),
                'errors': len(items)-len(times), 'bleu': bs.score, 'chrf': cs.score,
                'bleu_signature': str(bleu.get_signature()), 'chrf_signature': str(chrf.get_signature()),
                'lexical_all_pass_count': passed, 'lexical_all_pass_rate': passed/len(items),
                'lexical_checks_passed': sum(x['lexical_checks_passed'] for x in items),
                'lexical_checks_total': sum(x['lexical_checks_total'] for x in items),
                'mean_latency_seconds': statistics.mean(times) if times else None,
                'median_latency_seconds': statistics.median(times) if times else None,
                'p95_latency_seconds': percentile(times, .95),
                'human_meaning_accuracy': None, 'human_critical_preservation_rate': None}

    report = {'model': MODEL_NAME, 'device': str(next(model.parameters()).device),
              'python': platform.python_version(), 'torch': torch.__version__,
              'transformers': transformers.__version__, 'sacrebleu': sacrebleu.__version__,
              'corpus_sha256': hashlib.sha256(CORPUS.encode('utf-8')).hexdigest(),
              'reference_status': 'synthetic, drafted by assistant; not independently reviewed',
              'model_load_seconds': load_seconds, 'warmup_inference_seconds': warmup_seconds,
              'overall': metrics(details),
              'by_category': {c: metrics([x for x in details if x['category']==c])
                              for c in sorted({x['category'] for x in details})},
              'limitations': ['Single reference per item; BLEU and chrF are lexical overlap metrics.',
                              'Regex screening is not a semantic accuracy or safety metric.',
                              'Human review fields intentionally empty.',
                              'Synthetic corpus, no verified independence from pretrained model data.',
                              'No downstream intention classification measured.',
                              'Latency excludes model loading and warmup; successful calls only.']}
    (out/'summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report['overall'], ensure_ascii=False, indent=2))
    print('RESULTS:', out)


if __name__ == '__main__':
    main()
