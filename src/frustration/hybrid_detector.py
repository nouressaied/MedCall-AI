"""Fusion interprétable, seuil calibré sur validation, repli lexical explicite."""
import json
from pathlib import Path
from .lexical_detector import lexical_signals


class WP5Detector:
    def __init__(self, model_dir="models/frustration", load_neural=True):
        self.model_dir = Path(model_dir)
        self.neural = None
        self.threshold = 0.65  # repli lexical SEULEMENT, non prétendu optimisé
        self.alpha = 0.7
        if (self.model_dir / "threshold.json").is_file():
            cfg = json.loads((self.model_dir / "threshold.json").read_text(encoding="utf-8"))
            self.threshold = float(cfg.get("threshold", self.threshold))
            self.alpha = float(cfg.get("alpha", self.alpha))
        if load_neural and (self.model_dir / "mlp.pt").is_file():
            from .neural_detector import NeuralFrustrationDetector
            self.neural = NeuralFrustrationDetector(self.model_dir)

    def predict(self, text: str, previous_assistant: str = "", repeated_question: bool = False) -> dict:
        lex = lexical_signals(text, previous_assistant, repeated_question)
        neural_score = self.neural.score(text) if self.neural is not None else None
        if neural_score is None:
            score = lex["score"]
            source = "LEXICAL_ONLY_UNTRAINED"
        else:
            score = self.alpha * neural_score + (1 - self.alpha) * lex["score"]
            source = "HYBRID_MLP_LEXICON"
        # Les reproches directs contre le système restent détectables.
        if lex["explicit_system"]:
            score = max(score, lex["score"])
        # Un simple refus sans reproche explicite n'est pas un conflit avec l'assistant.
        # Le plafond est une garde métier, distincte du score neuronal brut.
            # Protection contre les refus ordinaires
# et les corrections polies, sans reproche explicite.
        # MEDCALL_WP5_WP6_FINAL_FIX_20261119
        # Confirmation brève : neutralité si aucun reproche explicite.
        if lex.get("plain_refusal") or lex.get("polite_correction") or lex.get("short_acknowledgement"):
            score = min(score, max(0.0, self.threshold - 0.01))

        # MEDCALL_WP5_CONTEXT_GUARDS_V1

        neutral_admin_guard = bool(
            lex.get("neutral_admin")
        )

        polite_repeat_guard = bool(
            lex.get("polite_repeat")
        )

        exam_correction_guard = bool(
            lex.get("exam_correction")
        )

        contextual_guard = (
            neutral_admin_guard
            or polite_repeat_guard
            or exam_correction_guard
        )

        if contextual_guard and not lex.get("explicit_system"):
            score = min(
                score,
                max(0.0, self.threshold - 0.01)
            )

        # MEDCALL_WP5_NEUTRAL_CONTEXT_V3
        import re
        from .lexical_detector import normalize

        normalized = re.sub(
            r"[^\w\s]", " ", normalize(text)
        )
        normalized = " ".join(normalized.split())

        short_polite_refusal = normalized in {
            "non merci",
            "non merci beaucoup",
            "non pas maintenant merci",
            "pas pour le moment merci"
        }

        external_fatigue = bool(re.fullmatch(
            r"je suis (?:tres |vraiment )?"
            r"(?:fatigu\w*|epuis\w*|lass\w*) "
            r"(?:de devoir |de )?"
            r"(?:repeter|recommencer|refaire) "
            r"(?:mes|les) exercices"
            r"(?: de reeducation| physiques)?",
            normalized
        ))

        if (
            (short_polite_refusal or external_fatigue)
            and not lex["explicit_system"]
            and not lex["rule_hits"]
            and lex["score"] == 0.0
        ):
            score = min(
                score,
                max(0.0, self.threshold - 0.01)
            )

        detected = score >= self.threshold
        return {

            "neutral_admin_guard": neutral_admin_guard,
            "polite_repeat_guard": polite_repeat_guard,
            "exam_correction_guard": exam_correction_guard,
            "polite_correction_guard": bool(lex.get("polite_correction")),
            "label": "FRUSTRATED" if detected else "NEUTRAL",
            "frustration_detected": bool(detected),
            "frustration_score": round(float(score), 4),
            "threshold": round(self.threshold, 4),
            "target": "SYSTEM" if detected else "NOT_ESTABLISHED",
            "source": source,
            "neural_score": None if neural_score is None else round(float(neural_score), 4),
            "lexical_score": lex["score"],
            "uncertain": lex["uncertain"],
            "rule_hits": lex["rule_hits"],
            "plain_refusal_guard": bool(lex.get("plain_refusal")),
            "short_acknowledgement_guard": bool(lex.get("short_acknowledgement")),
            "calibrated": neural_score is not None and (self.model_dir / "threshold.json").is_file(),
        }
