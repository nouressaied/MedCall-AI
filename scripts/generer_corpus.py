"""MedCall-AI : génère un corpus fictif annoté et des WAV synthétiques.
Usage depuis la racine du projet: python scripts/generer_corpus.py
Sans dépendances Python externes. Sous Windows, audio via System.Speech (PowerShell).
"""
import csv
import json
import random
import re
import shutil
import subprocess
import sys
import unicodedata
import wave
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / 'data' / 'catalogue_examens.csv'
OUTPUT = ROOT / 'data' / 'rag_corpus_v1'
SEED = 20261118
RNG = random.Random(SEED)

INTENTS = ('GENERAL_INFO', 'DOCTOR_AVAILABILITY', 'EXAM_AVAILABILITY', 'BOOK_APPOINTMENT')
DOCTORS = ['Dr Amira Ben Salem', 'Dr Karim Mansour']
DAYS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi']
HOURS = ['9 h', '10 h', '11 h', '14 h', '15 h', '16 h']

# Ne pas attribuer les mêmes énoncés à plusieurs intentions.
GENERAL = [
    "Quels sont vos horaires d'ouverture ?", "Le centre est-il ouvert le samedi ?",
    "À quelle heure fermez-vous ?", "Où se situe le centre ?",
    "Quelle est votre adresse ?", "Comment venir jusqu'à votre centre ?",
    "Quel est votre numéro de téléphone ?", "Comment contacter le secrétariat ?",
    "Acceptez-vous les cartes bancaires ?", "Quels moyens de paiement acceptez-vous ?",
    "Faut-il une ordonnance pour venir ?", "Quels documents apporter au centre ?",
    "Comment recevoir mes résultats ?", "À qui demander mon compte rendu ?",
    "Le centre est-il ouvert le dimanche ?", "Avez-vous un parking ?",
    "Est-ce que le centre est accessible en fauteuil roulant ?", "Peut-on vous joindre par e-mail ?",
    "Quels examens propose votre centre ?", "Pouvez-vous m'expliquer comment fonctionne le centre ?",
    "Comment se déroule une IRM du genou ?", "Comment se préparer à une IRM ?",
    "Est-ce qu'une IRM utilise les rayons X ?", "À qui poser mes questions sur la préparation ?",
    "Combien de temps dure une IRM du genou ?", "Qui interprète les résultats d'imagerie ?",
]

# Ambiguïtés et erreurs de transcription à tester, sans promettre un matching parfait.
CONFUSIONS = [
    {'canonical': 'IRM', 'variants': ['i r m', 'irm', 'imagerie par résonance magnétique', 'air aime'], 'type': 'sigle_STT'},
    {'canonical': 'scanner', 'variants': ['scaner', 'scan', 'TDM', 'tomodensitométrie'], 'type': 'synonyme_STT'},
    {'canonical': 'échographie', 'variants': ['echographie', 'écho', 'échograhie', 'ultrasons'], 'type': 'accent_synonyme_STT'},
    {'canonical': 'radiographie', 'variants': ['radio', 'radiographie', 'radiograhie'], 'type': 'abréviation_STT'},
    {'canonical': 'genou', 'variants': ['genoux', "g'nou"], 'type': 'forme_orale'},
    {'canonical': 'épaule', 'variants': ['epaule', 'épaule'], 'type': 'accent'},
    {'canonical': 'droite', 'variants': ['droit', 'droite', 'à droite'], 'type': 'lateralite'},
    {'canonical': 'gauche', 'variants': ['gauche', 'à gauche'], 'type': 'lateralite'},
    {'canonical': 'Dr Amira Ben Salem', 'variants': ['Amira Ben Salam', 'Emira Bensalem', 'Amira Ben Salem'], 'type': 'nom_STT'},
    {'canonical': 'Dr Karim Mansour', 'variants': ['Karim Mansour', 'Dr Karim Mansour'], 'type': 'nom_STT'},
    {'canonical': 'rendez-vous', 'variants': ['rendez vous', 'rdv', 'rendez-vous'], 'type': 'abréviation'},
]


def read_csv(path):
    if not path.is_file():
        raise SystemExit(f'Catalogue introuvable : {path}. Lancez depuis MedCall-AI après avoir installé ce script dans scripts/.')
    with path.open('r', encoding='utf-8-sig', newline='') as f:
        sample = f.read(4096); f.seek(0)
        dialect = csv.Sniffer().sniff(sample, delimiters=',;')
        records = list(csv.DictReader(f, dialect=dialect))
    expected = {'exam_id', 'nom_examen', 'modalite', 'region', 'lateralite', 'synonymes'}
    if not records or not expected.issubset(records[0]):
        raise SystemExit(f'Colonnes exigées : {sorted(expected)}')
    ids = [r['exam_id'].strip() for r in records]
    if len(ids) != len(set(ids)):
        raise SystemExit('IDs dupliqués dans le catalogue.')
    if len(records) != 92:
        print(f'ATTENTION : {len(records)} examens chargés (92 attendus pour ton projet).')
    return [{key: str(row.get(key, '')).strip() for key in expected} for row in records]


def generate(exams):
    rows = []; seen = set()
    def add(text, intent, subintent, exam=None, doctor=None, source='synthetic_template'):
        text = ' '.join(text.split())
        key = text.casefold()
        if key in seen:
            return
        seen.add(key)
        rows.append({
            'utterance_id': f'U{len(rows)+1:05d}', 'text_fr': text,
            'intent_main': intent, 'sub_intent': subintent,
            'exam_id': exam['exam_id'] if exam else '',
            'modalite': exam['modalite'] if exam else '',
            'region': exam['region'] if exam else '',
            'lateralite': exam['lateralite'] if exam else '',
            'doctor_name': doctor or '', 'origin': source, 'split': ''
        })
    for q in GENERAL:
        add(q, 'GENERAL_INFO', 'EXAM_INFO' if any(x in q.lower() for x in ['irm', 'imagerie', 'rayons', 'préparation', 'résultats']) else 'ADMIN_INFO')
    for i in range(60):
        base = GENERAL[i % len(GENERAL)].rstrip(' ?')
        prefixes = ["Bonjour, ", "S'il vous plaît, ", "Excusez-moi, ", "Je voudrais savoir : "]
        add(prefixes[i % 4] + base[0].lower() + base[1:] + ' ?', 'GENERAL_INFO', 'ADMIN_OR_EXAM_INFO')

    for doctor in DOCTORS:
        short = doctor.replace('Dr ', '')
        first = short.split()[0]
        for day in DAYS:
            for hour in HOURS:
                add(f"Est-ce que {doctor} est disponible {day} à {hour} ?", 'DOCTOR_AVAILABILITY', 'DOCTOR_SLOT', doctor=doctor)
                add(f"Le docteur {first} travaille-t-il {day} à {hour} ?", 'DOCTOR_AVAILABILITY', 'DOCTOR_SCHEDULE', doctor=doctor)
        for q in [f"Quels sont les horaires du {doctor} ?", f"Est-ce que {short} travaille le vendredi ?", f"Le docteur {first} est-il libre demain ?", f"Puis-je connaître les disponibilités de {short} ?", f"Quand est disponible {doctor} ?"]:
            add(q, 'DOCTOR_AVAILABILITY', 'DOCTOR_SCHEDULE', doctor=doctor)
    for exam in exams:
        name = exam['nom_examen']
        synonyms = [x.strip() for x in re.split(r'[|;]', exam['synonymes']) if x.strip()]
        label = synonyms[0] if synonyms else name
        templates_avail = [
            f"Y a-t-il une disponibilité pour {name} vendredi ?",
            f"Avez-vous un créneau pour {name} demain ?",
            f"Quels créneaux sont libres pour {name} ?",
            f"Est-ce que {label} est disponible lundi à 10 h ?",
            f"Pouvez-vous vérifier les disponibilités de {name} ?",
        ]
        templates_book = [
            f"Je voudrais réserver {name}.",
            f"Je souhaite prendre rendez-vous pour {name}.",
            f"Pouvez-vous me fixer un rendez-vous pour {name} vendredi ?",
            f"Je veux programmer {label} la semaine prochaine.",
        ]
        for sentence in templates_avail:
            add(sentence, 'EXAM_AVAILABILITY', 'EXAM_SLOT', exam)
        for sentence in templates_book:
            add(sentence, 'BOOK_APPOINTMENT', 'NEW_APPOINTMENT', exam)

    # Groupes de formulation séparés afin que des phrases presque identiques
    # ne soient pas réparties aléatoirement entre entraînement et test.
    # Jeu synthétique de démarrage uniquement ; un vrai test nécessite un
    # jeu de voix et de phrases humaines indépendantes.
    RNG.shuffle(rows)
    for i, row in enumerate(rows):
        row['utterance_id'] = f'U{i+1:05d}'
        # Split groupé par gabarit en aval recommandé ; ici corpus non splitté.
        row['split'] = 'UNASSIGNED'
    return rows


def save_csv(path, rows, fields):
    with path.open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)


def synth_sapi(text, output):
    # Windows 11 PowerShell Windows Speech (voix FR si installée)
    import base64
    b64 = base64.b64encode(text.encode('utf-8')).decode('ascii')
    script = f'''Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$fr = $s.GetInstalledVoices() | Where-Object {{ $_.VoiceInfo.Culture.Name -like 'fr*' }} | Select-Object -First 1
if ($null -eq $fr) {{ throw 'Aucune voix française SAPI installée' }}
$s.SelectVoice($fr.VoiceInfo.Name)
$s.SetOutputToWaveFile('{str(output).replace("'", "''")}')
$s.Speak([System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String('{b64}')))
$s.Dispose()
'''
    result = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', script], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or 'SAPI indisponible')


def synth_espeak(text, output):
    exe = shutil.which('espeak-ng') or shutil.which('espeak')
    if not exe:
        raise RuntimeError('Aucun moteur eSpeak trouvé')
    subprocess.run([exe, '-v', 'fr', '-s', '145', '-w', str(output), text], check=True, stdout=subprocess.DEVNULL)


def make_audio(rows, directory, count=24):
    directory.mkdir(parents=True, exist_ok=True)
    selected = []
    for intent in INTENTS:
        subset = [r for r in rows if r['intent_main'] == intent]
        selected.extend(subset[:count // 4])
    manifest = []
    for i, row in enumerate(selected, 1):
        name = f'A{i:03d}.wav'; file = directory / name
        try:
            if sys.platform == 'win32':
                synth_sapi(row['text_fr'], file)
            else:
                synth_espeak(row['text_fr'], file)
            with wave.open(str(file), 'rb') as w:
                sec = round(w.getnframes()/w.getframerate(), 3)
            manifest.append({
                'audio_id': f'A{i:03d}', 'file': f'audio/{name}', 'text_fr': row['text_fr'],
                'intent_main': row['intent_main'], 'utterance_id': row['utterance_id'],
                'speaker': 'synthetic_fr', 'duration_seconds': sec
            })
        except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
            print(f'Audio arrêté ({exc}). Pour Windows, installer une voix SAPI française, ou enregistrer des WAV réels.')
            break
    return manifest


def main():
    exams = read_csv(CATALOG)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    rows = generate(exams)
    save_csv(OUTPUT/'intentions_annotees.csv', rows, list(rows[0]))
    save_csv(OUTPUT/'catalogue_enrichi.csv', exams, ['exam_id','nom_examen','modalite','region','lateralite','synonymes'])
    (OUTPUT/'confusions_frequentes.json').write_text(json.dumps(CONFUSIONS, ensure_ascii=False, indent=2), encoding='utf-8')
    manifest = make_audio(rows, OUTPUT/'audio')
    if manifest:
        save_csv(OUTPUT/'audio_manifest.csv', manifest, list(manifest[0]))
    stats = Counter(x['intent_main'] for x in rows)
    summary = {'exam_count': len(exams), 'utterance_count': len(rows), 'audio_count': len(manifest), 'counts_by_intent': dict(stats), 'synthetic': True, 'evaluation_note': 'Ne pas utiliser ce corpus synthétique pour annoncer une précision réelle sans test humain indépendant.'}
    (OUTPUT/'rapport_generation.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    assert len(rows) >= 200
    assert set(INTENTS).issubset(stats)
    if len(manifest) < 20:
        print('ATTENTION : moins de 20 WAV. Vérifiez la voix française SAPI puis relancez. Les CSV sont prêts.')

if __name__ == '__main__':
    main()
