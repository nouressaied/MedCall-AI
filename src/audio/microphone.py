
from datetime import datetime
from pathlib import Path

import sounddevice as sd
import soundfile as sf


BASE_DIR = Path(__file__).resolve().parents[2]

AUDIO_DIR = BASE_DIR / "data" / "audio" / "recordings"

SAMPLE_RATE = 16000
DURATION = 7


def enregistrer_microphone(duree=DURATION):
    """
    Enregistre la voix du patient avec le microphone
    et sauvegarde l'audio dans un fichier WAV.
    """

    AUDIO_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    nom_fichier = (
        "patient_"
        + datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        + ".wav"
    )

    chemin = AUDIO_DIR / nom_fichier

    print(f"\n[MICROPHONE] Parlez pendant {duree} secondes...")

    audio = sd.rec(
        int(duree * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="float32"
    )

    sd.wait()

    sf.write(
        str(chemin),
        audio,
        SAMPLE_RATE
    )

    print("[MICROPHONE] Enregistrement terminé.")
    print("[MICROPHONE] Fichier :", chemin)

    return str(chemin)


if __name__ == "__main__":
    enregistrer_microphone()

