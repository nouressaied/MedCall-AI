"""List or compare installed French SAPI5 voices with a fixed fictional sentence."""
import argparse
import json
from pathlib import Path
from time import perf_counter
from src.audio.tts import list_french_voices, generer_reponse_vocale


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--list-json', action='store_true')
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--output', default='results/tts_voice_preview')
    args = parser.parse_args()
    voices = list_french_voices()
    if args.list_json:
        print(json.dumps(voices, ensure_ascii=True))
        return
    print(json.dumps(voices, ensure_ascii=False, indent=2))
    if args.preview:
        output = Path(args.output); output.mkdir(parents=True, exist_ok=True)
        report = []
        for i, voice in enumerate(voices):
            path = output / f'voice_{i+1:02}.wav'
            start = perf_counter()
            try:
                stats = generer_reponse_vocale('Bonjour, bienvenue chez MedCall. Avez-vous une date en tête pour votre rendez-vous ?', path, voice_id=voice['id'])
                report.append({**voice, 'file':path.name,'generation_ms':round((perf_counter()-start)*1000,2),**stats})
            except Exception as exc:
                report.append({**voice, 'error':type(exc).__name__})
        (output/'comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('Échantillons et mesures :', output)

if __name__=='__main__': main()
