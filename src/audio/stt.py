"""WP2 V2: conservative acoustic gate and Whisper confidence heuristics."""
from pathlib import Path
from functools import lru_cache
import math
import sys
from .audio_quality import analyse_audio, decision

MODEL_SIZE = "medium"
LANGUE = "fr"

# MEDCALL_WHISPER_V4
MEDICAL_PROMPT = (
    "Conversation en francais dans un centre d'imagerie medicale. "
    "Prise de rendez-vous, horaires, disponibilites et examens : "
    "IRM, scanner, radiographie, echographie."
)

MEDICAL_HOTWORDS = (
    "IRM, scanner, radiographie, echographie, genou, epaule, "
    "cheville, hanche, poignet, coude, avant-bras, rachis, "
    "cervical, lombaire, thoracique, abdominal, pelvien, "
    "thyroidienne, droit, droite, gauche, bilateral"
)


# MEDCALL_GPU_OPTIMIZATION
import os
import sysconfig

_DLL_HANDLES = []
_GPU_DISABLED = False

def _configure_cuda_dlls():
    root = Path(sysconfig.get_paths()["purelib"]) / "nvidia"

    if os.name == "nt" and root.is_dir():
        folders = sorted({p.parent.resolve() for p in root.rglob("*.dll")})

        if folders:
            os.environ["PATH"] = (
                os.pathsep.join(map(str, folders))
                + os.pathsep
                + os.environ.get("PATH", "")
            )

        for folder in folders:
            _DLL_HANDLES.append(
                os.add_dll_directory(str(folder))
            )

@lru_cache(maxsize=1)
def get_model():
    from faster_whisper import WhisperModel
    import ctranslate2

    if not _GPU_DISABLED and os.environ.get("MEDCALL_STT_DEVICE") != "cpu":
        try:
            _configure_cuda_dlls()

            if ctranslate2.get_cuda_device_count() > 0:
                model = WhisperModel(
                    MODEL_SIZE,
                    device="cuda",
                    compute_type="int8_float16"
                )
                print("[STT DEVICE] CUDA | INT8_FLOAT16")
                return model

        except (RuntimeError, OSError):
            print("[STT] GPU indisponible, repli CPU")

    print("[STT DEVICE] CPU | INT8")
    return WhisperModel(
        MODEL_SIZE,
        device="cpu",
        compute_type="int8"
    )

def _transcribe_segments(audio, **options):
    global _GPU_DISABLED

    try:
        segments, info = get_model().transcribe(audio, **options)
        return list(segments), info

    except (RuntimeError, OSError):
        if _GPU_DISABLED or os.environ.get("MEDCALL_STT_DEVICE") == "cpu":
            raise

        print("[STT] Erreur inference, nouvel essai CPU")
        _GPU_DISABLED = True
        get_model.cache_clear()

    segments, info = get_model().transcribe(audio, **options)
    return list(segments), info


def gate(prediction, logprob, no_speech):
    if not prediction.strip():
        return 'REPEAT_EMPTY'
    if logprob is None or no_speech is None or not all(math.isfinite(v) for v in (logprob,no_speech)):
        return 'REPEAT_MISSING_CONFIDENCE'
    if logprob < -1.0:
        return 'REPEAT_LOW_CONFIDENCE'
    if no_speech > .6 and logprob < -.7:
        return 'REPEAT_UNCERTAIN_SPEECH'
    return 'ACCEPT'

def transcrire_audio(chemin_audio, *, beam_size=5, name_context=False):
    if beam_size not in (1, 3, 5):
        raise ValueError("beam_size must be 1, 3 or 5")
    chemin = Path(chemin_audio)
    if not chemin.is_file():
        raise FileNotFoundError(chemin)
    m = analyse_audio(chemin)
    acoustic = decision(m)
    result = dict(transcription='', langue=LANGUE, confiance_langue=None,
                  status='REJECT_ACOUSTIC', acoustic_decision=acoustic,
                  quality=m, avg_logprob=None, no_speech_prob_max=None)
    # MEDCALL_WP2_WORD_METADATA_V1
    result["words"] = []
    result["transcription_originale"] = ""

    if acoustic != 'REJECT':
        segments, _ = _transcribe_segments(str(chemin), language=LANGUE,
            task='transcribe',
            beam_size=5,
            vad_filter=True,
            condition_on_previous_text=False,
            initial_prompt=("Le patient indique son prénom et son nom de famille. Transcrire fidèlement les mots prononcés, y compris un éventuel refus ou une autre demande." if name_context else MEDICAL_PROMPT),
            hotwords=None if name_context else MEDICAL_HOTWORDS,
            word_timestamps=True)
        segments = list(segments)
        hyp = ' '.join(s.text.strip() for s in segments if s.text.strip()).strip()
        lp = sum(float(s.avg_logprob) for s in segments)/len(segments) if segments else None
        ns = max((float(s.no_speech_prob) for s in segments), default=None)
        status = gate(hyp, lp, ns)
        result.update(status=status, avg_logprob=lp, no_speech_prob_max=ns,
                      transcription_originale=hyp)
        if status == 'ACCEPT':
            result['transcription'] = hyp

            for segment in segments:
                for word in getattr(segment, "words", None) or []:
                    result["words"].append({
                        "word": word.word.strip(),
                        "start": float(word.start),
                        "end": float(word.end),
                        "probability": float(word.probability)
                    })
    return result

if __name__ == '__main__':
    if len(sys.argv)!=2:
        sys.exit('Usage: python -m src.audio.stt FILE')
    print(transcrire_audio(sys.argv[1]))
