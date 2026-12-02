"""Patch contrôlé, idempotent, de app.py. N'y touche qu'avec --apply.
Sauvegarde .bak_wp5 ; refusera de modifier un code structurellement inconnu.
Ne modifie ni la base SQLite ni la logique de réservation.
"""
import argparse
import ast
from pathlib import Path

MARKER = "# MEDCALL_WP5_INTEGRATION_V1"


def patched(source: str) -> str:
    if MARKER in source:
        return source
    expected = {
        "def traiter_message(texte, session):": 1,
        "def _repondre_booking_avec_trace(dialogue, texte):": 1,
        "contrat = build_booking_contract(plan, dialogue, resultat, trace, total)": 1,
        "    session = nouvelle_session()": 1,
    }
    for anchor, minimum in expected.items():
        if source.count(anchor) < minimum:
            raise ValueError(f"WP5 non installé : structure WP6 inattendue : {anchor}")
    if source.count("_repondre_booking_avec_trace(") < 2:
        raise ValueError("WP5 non installé : appels WP6 introuvables")

    # Conserve le programme WP6 et ajoute seulement une détection en amont.
    source = source.replace("def _repondre_booking_avec_trace(dialogue, texte):",
                            "def _repondre_booking_avec_trace(dialogue, texte, session=None):", 1)
    source = source.replace("    validate_contract(contrat)\n",
'''    if session is not None and isinstance(session.get("_wp5_last"), dict):
        _wp5 = session["_wp5_last"]
        contrat["sentiment"] = {
            "label": _wp5["label"], "source": _wp5["source"],
            "frustration_score": _wp5["frustration_score"],
            "threshold": _wp5["threshold"], "target": _wp5["target"],
        }
    validate_contract(contrat)
''', 1)
    # Toutes les occurrences sont dans traiter_message, ne jamais passer une session implicite inexistante.
    source = source.replace("_repondre_booking_avec_trace(dialogue, texte)",
                            "_repondre_booking_avec_trace(dialogue, texte, session=session)")
    source = source.replace("_repondre_booking_avec_trace(session[\"booking\"], texte)",
                            "_repondre_booking_avec_trace(session[\"booking\"], texte, session=session)")

    # Wrapper le message, sans modifier le moteur de routage existant et sans toucher à SQLite.
    anchor = "def main():"
    if anchor not in source:raise ValueError("Main introuvable ; aucun changement")
    wrapper = '''# MEDCALL_WP5_INTEGRATION_V1
# Détection exécutée localement, sans appel Llama ni modification du calendrier.
from src.frustration import WP5Detector as _WP5Detector
_WP5_ENGINE = None
_traiter_message_sans_wp5 = traiter_message


def traiter_message(texte, session):
    global _WP5_ENGINE
    if _WP5_ENGINE is None:
        try:
            _WP5_ENGINE = _WP5Detector()
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            print("[WP5] Modèle indisponible ; repli lexical:", type(exc).__name__)
            _WP5_ENGINE = _WP5Detector(load_neural=False)
    result = _WP5_ENGINE.predict(texte)
    session["_wp5_last"] = result
    print("[WP5]", {k: result[k] for k in ("label", "frustration_score", "source", "target")})
    answer = _traiter_message_sans_wp5(texte, session)
    # Ne pas court-circuiter l'agent ; recommander le secrétariat sans changer la réservation.
    if (result["frustration_detected"] and isinstance(answer, str)
            and "secrétariat" not in answer.casefold() and "agent humain" not in answer.casefold()):
        answer += " Je comprends votre mécontentement. Souhaitez-vous être orienté vers le secrétariat ?"
    return answer


'''
    source = source.replace(anchor, wrapper + anchor, 1)
    ast.parse(source)
    return source


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--apply", action="store_true")
    p.add_argument("--path", default="app.py")
    args=p.parse_args()
    path=Path(args.path)
    original=path.read_text(encoding="utf-8")
    changed=patched(original)
    if original==changed:
        print("[WP5] Déjà installé. Aucun changement.")
        return
    if not args.apply:
        print("[WP5] Vérification de compatibilité OK ; ajouter --apply pour installer")
        return
    backup=path.with_name(path.name+".bak_wp5")
    if backup.exists():
        raise FileExistsError(f"Sauvegarde existante {backup}. Aucun remplacement automatique")
    backup.write_text(original,encoding="utf-8")
    path.write_text(changed,encoding="utf-8")
    print(f"[WP5] Intégration terminée : {path}. Sauvegarde : {backup}")

if __name__=="__main__":main()
