
import os
import pyttsx3


# ==========================================================
# CONFIGURATION TTS
# ==========================================================

def initialiser_tts():
    """
    Initialise la synthèse vocale Windows SAPI5.
    Sélectionne une voix française si disponible.
    """

    moteur = pyttsx3.init("sapi5")

    moteur.setProperty("rate", 155)
    moteur.setProperty("volume", 1.0)

    voix_disponibles = moteur.getProperty("voices")

    voix_francaise = None

    for voix in voix_disponibles:

        nom = str(voix.name).lower()

        langues = str(
            getattr(voix, "languages", [])
        ).lower()

        if (
            "french" in nom
            or "français" in nom
            or "fr-fr" in langues
            or "fr_fr" in langues
            or "france" in nom
        ):
            voix_francaise = voix.id
            break

    if voix_francaise:
        moteur.setProperty(
            "voice",
            voix_francaise
        )
        print("Voix française sélectionnée.")
    else:
        print(
            "Attention : aucune voix française "
            "détectée. Utilisation de la voix "
            "Windows par défaut."
        )

    return moteur


# ==========================================================
# GENERATION DE LA REPONSE VOCALE
# ==========================================================

def parler(texte):
    """
    Prononce une réponse textuelle.
    """

    if not texte or not texte.strip():
        return

    moteur = initialiser_tts()

    print("\n[TTS] Synthèse vocale en cours...")

    moteur.say(preparer_texte_vocal(texte))
    moteur.runAndWait()

    moteur.stop()

    print("[TTS] Réponse vocale terminée.")


# ==========================================================
# TEST
# ==========================================================

def _sapi_tokens():
    from comtypes.client import CreateObject
    categorie = CreateObject("SAPI.SpObjectTokenCategory")
    categorie.SetId(r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech\Voices", False)
    return categorie.EnumerateTokens()


def _is_french(token):
    try:
        return any(int(code, 16) & 0x3FF == 0x0C
                   for code in token.GetAttribute("Language").split(";") if code)
    except (ValueError, TypeError, AttributeError):
        return False


def list_french_voices():
    tokens = _sapi_tokens()
    return [{"id": str(token.Id), "label": str(token.GetDescription())}
            for token in (tokens.Item(i) for i in range(tokens.Count))
            if _is_french(token)]


def generer_wav_sapi5(texte, destination, voice_id=None):
    """SAPI5 local: explicit selection, no cloud synthesis."""
    from comtypes.client import CreateObject
    tokens = _sapi_tokens()
    if tokens.Count == 0:
        raise RuntimeError("Aucune voix SAPI5 disponible")
    requested = voice_id or os.getenv("MEDCALL_TTS_VOICE", "").strip()
    voix = CreateObject("SAPI.SpVoice")
    french = [token for token in (tokens.Item(i) for i in range(tokens.Count)) if _is_french(token)]
    if requested:
        matches = [token for token in french if str(token.Id) == requested]
        if len(matches) != 1:
            raise ValueError("Voix française SAPI5 indisponible")
        voix.Voice = matches[0]
    else:
        voix.Voice = french[0] if french else tokens.Item(0)
    voix.Rate = max(-10, min(10, int(os.getenv("MEDCALL_TTS_RATE", "-2"))))
    voix.Volume = 100
    flux = CreateObject("SAPI.SpFileStream")
    flux.Open(str(destination), 3, False)  # SSFMCreateForWrite
    try:
        voix.AudioOutputStream = flux
        voix.Speak(texte, 0)  # Synthèse synchrone
    finally:
        flux.Close()



# MEDCALL_UNIFIED_TTS_V1

def preparer_texte_vocal(texte):
    import re

    corrections = {
        "preciser": "pr\u00e9ciser",
        "eviter": "\u00e9viter",
        "souhaite": "souhaite",
        "secretariat": "secr\u00e9tariat",
        "creneau": "cr\u00e9neau",
        "creneaux": "cr\u00e9neaux",
        "aupres": "aupr\u00e8s",
        "verifier": "v\u00e9rifier",
        "reservation": "r\u00e9servation",
        "disponibilites": "disponibilit\u00e9s",
        "ete": "\u00e9t\u00e9",
        "deja": "d\u00e9j\u00e0",
    }

    text = str(texte).strip()

    for old, new in corrections.items():
        text = re.sub(
            r"\b" + re.escape(old) + r"\b",
            new,
            text
        )

    text = re.sub(
        r"\ba jeun\b",
        "\u00e0 jeun",
        text,
        flags=re.IGNORECASE
    )

    return text


def generer_reponse_vocale(texte, destination, voice_id=None):
    import wave
    from pathlib import Path

    text = preparer_texte_vocal(texte)

    if not text:
        raise ValueError("Texte vocal vide")

    destination = Path(destination)

    generer_wav_sapi5(text, destination, voice_id=voice_id)

    with wave.open(str(destination), "rb") as audio:
        frames = audio.getnframes()
        rate = audio.getframerate()

        if not frames or not rate:
            raise RuntimeError("Audio TTS vide")

        return {
            "duration_seconds": frames / rate,
            "sample_rate": rate,
            "size_bytes": destination.stat().st_size,
        }


if __name__ == "__main__":

    texte_test = (
        "Bonjour, bienvenue au centre "
        "d'imagerie médicale. "
        "Je suis MedCall AI, votre assistant vocal. "
        "Comment puis-je vous aider aujourd'hui ?"
    )

    parler(texte_test)
