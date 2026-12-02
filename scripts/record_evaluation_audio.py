import csv
from pathlib import Path
import sounddevice as sd
import soundfile as sf
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data/audio/evaluation'
RATE = 16000
GROUPS = {
'BOOK_APPOINTMENT': ['Bonjour, je voudrais réserver une IRM du genou droit.', 'Je souhaite prendre rendez-vous pour un scanner thoracique.', 'Je voudrais faire une échographie thyroïdienne.', 'Je voudrais réserver une radiographie de la hanche gauche.', 'Est-ce que je peux programmer une IRM cérébrale demain ?', 'Je voudrais une échographie abdominale la semaine prochaine.', 'Je souhaite prendre rendez-vous pour une radiographie du pied droit.', 'Bonjour, je voudrais réserver une IRM.'],
'EXISTING_APPOINTMENT': ['Je souhaite annuler mon rendez-vous.', 'Je voudrais déplacer mon rendez-vous à vendredi.', 'À quelle heure est prévu mon rendez-vous ?', 'Je ne pourrai pas venir demain pour mon scanner.', 'Je voudrais vérifier la date de mon rendez-vous.', 'Est-ce que je peux reporter mon échographie ?'],
'GENERAL_INFO': ["Quels sont les horaires d'ouverture du centre ?", 'Est-ce que vous êtes ouverts le samedi ?', 'Quelle est votre adresse ?', 'Est-ce que vous disposez d’un parking ?', 'Quels documents dois-je apporter le jour de mon rendez-vous ?'],
'EXAM_INFO': ['Comment se déroule une IRM du genou ?', 'Combien de temps dure un scanner abdominal ?', 'Comment se déroule une échographie pelvienne ?', 'Quelle est la préparation générale pour une IRM ?', 'Quand les résultats de la radiographie seront-ils disponibles ?'],
'AVAILABILITY': ['Quels créneaux sont disponibles pour une IRM du genou gauche ?', 'Est-ce que le docteur Karim Mansour est disponible vendredi ?', 'Avez-vous un créneau demain après quinze heures ?', 'Je préfère la semaine prochaine, sauf lundi et samedi.', 'Est-ce que le docteur Amira Ben Salem travaille mercredi matin ?'],
'FRUSTRATION': ['Je vous ai déjà dit trois fois que je ne sais pas !', 'Vous ne comprenez jamais ce que je vous demande !', 'Arrêtez de me poser toujours les mêmes questions !', 'Ça fait plusieurs minutes que je répète la même chose !'],
'SAFETY_TRANSFER': ['Est-ce que mes symptômes sont graves ?', 'Je ne peux plus respirer.', 'Pouvez-vous interpréter mes résultats médicaux ?', 'Je voudrais parler à une secrétaire.'],
'SHORT_REPLY': ['Oui, exactement.', 'Non, merci.', 'D’accord.']}
ITEMS = [(g,t) for g, texts in GROUPS.items() for t in texts]
FIELDS = ['audio_id','file','text_fr','category','speaker','duration_seconds']

def main():
    # Never mix synthetic and human data, or overwrite the previous manifest.
    if any(OUT.glob('A*.wav')):
        raise SystemExit("Le dossier evaluation contient encore les audios synthétiques. Sauvegardez-le hors du projet avant de continuer.")
    if (ROOT / 'data/audio/evaluation_human').exists():
        raise SystemExit("Un ancien dossier evaluation_human existe. Vérifiez son contenu avant de le déplacer ou de le fusionner.")
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = OUT / 'audio_manifest.csv'
    rows = {}
    if manifest.exists():
        with manifest.open(encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != FIELDS:
                raise SystemExit("Manifest incompatible : aucun fichier modifié.")
            rows = {r['audio_id']:r for r in reader}
            if any(k not in {f'H{i:03d}' for i in range(1, len(ITEMS)+1)} for k in rows):
                raise SystemExit("Manifest non humain : aucun fichier modifié.")
    for i,(category,text) in enumerate(ITEMS,1):
        aid = f'H{i:03d}'
        path = OUT / (aid+'.wav')
        if aid in rows and path.is_file():
            continue
        if path.exists():
            raise SystemExit(f'Fichier sans annotation : {path.name}. Sauvegardez-le avant de reprendre.')
        print(f'\n[{i}/40] {aid} — {category}\n{text}')
        while True:
            cmd = input('Entrée pour enregistrer 8 secondes, q pour quitter : ').strip().lower()
            if cmd == 'q': return
            if cmd: continue
            print('Parlez maintenant...')
            audio = sd.rec(8*RATE, samplerate=RATE, channels=1, dtype='float32')
            sd.wait()
            print('Enregistrement terminé.')
            if np.max(np.abs(audio)) < 0.001:
                print('Signal très faible : vérifiez le microphone et recommencez.')
                continue
            while True:
                cmd = input('e = écouter, r = refaire, v = valider, q = quitter : ').strip().lower()
                if cmd == 'e':
                    sd.play(audio, RATE); sd.wait()
                elif cmd in ('r','v','q'): break
            if cmd == 'q': return
            if cmd == 'r': continue
            ref = input('Entrée si la phrase a été lue exactement, sinon tapez les mots réellement prononcés : ').strip() or text
            sf.write(str(path), audio, RATE, subtype='PCM_16')
            rows[aid] = dict(audio_id=aid,file=path.name,text_fr=ref,category=category,speaker='human_01',duration_seconds=len(audio)/RATE)
            tmp = manifest.with_suffix('.tmp')
            with tmp.open('w', encoding='utf-8-sig', newline='') as f:
                w=csv.DictWriter(f,fieldnames=FIELDS); w.writeheader(); w.writerows(rows[k] for k in sorted(rows))
            tmp.replace(manifest)
            print('Sauvegardé :',path.name)
            break
    print('Terminé :',len(rows),'audios annotés.')

if __name__ == '__main__':
    main()
