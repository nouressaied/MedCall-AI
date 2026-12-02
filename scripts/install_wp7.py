"""Install WP7 into the known MedCall app layout, with preview and backup."""
import argparse
import ast
from pathlib import Path
from datetime import datetime

MARK = "# MEDCALL_WP7_INTEGRATION_V1"

def patch(source):
    if MARK in source:
        return source
    def one(old,new):
        nonlocal source
        if source.count(old)!=1:
            raise ValueError("Ancre inattendue : "+old[:100])
        source=source.replace(old,new,1)
    # Observe only fixed business statuses.
    one('    contrat = build_booking_contract(plan, dialogue, resultat, trace, total)',
        '    if session is not None:\n        session["_wp7_status"] = resultat.get("status")\n    contrat = build_booking_contract(plan, dialogue, resultat, trace, total)')
    one('            print("[WP6 CLARIFICATION] UNKNOWN_INFORMATION | NO_LLM | NO_WRITE")',
        '            session["_wp7_status"] = "UNKNOWN_INFORMATION"\n            print("[WP6 CLARIFICATION] UNKNOWN_INFORMATION | NO_LLM | NO_WRITE")')
    one('    qualification = qualifier_demande(texte, intention_detaillee=intention)',
        '    qualification = qualifier_demande(texte, intention_detaillee=intention)\n'
        '    session["_wp7_route"] = qualification["route"]\n'
        '    if qualification["route"] == "HUMAN_TRANSFER" or (qualification["route"] == "NEW_APPOINTMENT" and not demande_dans_perimetre_medcall(texte)):\n'
        '        session["_wp7_route"] = "HUMAN_TRANSFER"\n'
        '        return "Assistance humaine nécessaire."')
    one('    if resolution.get("clarification_recommandee"):\n',
        '    if resolution.get("clarification_recommandee"):\n        session["_wp7_status"] = "INTENT_UNCERTAIN"\n')
    one('    validate_contract(contrat)',
        '    validate_contract(contrat)\n    if session is not None:\n        session["_wp7_route"] = "NEW_APPOINTMENT"\n        session["_wp7_exam"] = (contrat.get("exam") or {}).get("exam_id")')
    one('    prediction = classifier_intention(anglais)',
        '    prediction = classifier_intention(anglais)\n    session["_wp7_confidence"] = prediction.get("score")')
    # Avoid direct printing of sensitive text by the app. Other modules must be audited separately.
    for old,new in [
        ('print("[TRADUCTION]", anglais)','print("[TRADUCTION] OK")'),
        ('print("[CONTEXTE MEDECIN]", question_complete)','print("[CONTEXTE MEDECIN] question reconstruite")'),
        ('print("[CONTEXTE EXAMEN]", question_rag)','print("[CONTEXTE EXAMEN] question reconstruite")'),
        ('print("[AGENT CENTRAL JSON]", __import__("json").dumps(plan.as_dict(), ensure_ascii=False))','print("[AGENT CENTRAL] appels:", plan.llm_calls)'),
        ('print("[AGENT JSON]", __import__("json").dumps(plan_wp6.decision, ensure_ascii=False))','print("[AGENT JSON] décision structurée disponible")'),
        ('print("[AGENT EXECUTION]", __import__("json").dumps(trace, ensure_ascii=False))','print("[AGENT EXECUTION] outil protégé")'),
    ]:
        one(old,new)
    # Replace only WP5 wrapper with WP5+WP7 orchestration, preserving the business function.
    tree=ast.parse(source)
    wrappers=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="traiter_message"]
    if len(wrappers)!=2 or "_traiter_message_sans_wp5 = traiter_message" not in source:
        raise ValueError("Structure WP5 inattendue.")
    n=wrappers[-1]
    lines=source.splitlines(keepends=True)
    wrapper='''
# MEDCALL_WP7_INTEGRATION_V1
from src.agent import wp7 as _wp7

def _predict_wp5_for_wp7(texte):
    global _WP5_ENGINE
    if _WP5_ENGINE is None:
        try:
            _WP5_ENGINE = _WP5Detector()
        except (ImportError, OSError, RuntimeError, ValueError):
            print("[WP5] Repli lexical")
            _WP5_ENGINE = _WP5Detector(load_neural=False)
    result = _WP5_ENGINE.predict(texte)
    print("[WP5]", {k: result[k] for k in ("label","frustration_score","source","target")})
    return result

def traiter_message(texte, session):
    return _wp7.turn(texte, session, _traiter_message_sans_wp5,
                     _predict_wp5_for_wp7, filtrer_demande)
'''
    source="".join(lines[:n.lineno-1])+wrapper+"\n"+"".join(lines[n.end_lineno:])
    if source.count('                print("[WHISPER]", texte)')!=2:
        raise ValueError("Deux branches audio attendues.")
    source=source.replace('                print("[WHISPER]", texte)','                print("[WHISPER] transcription obtenue")')
    old='                print("[AUDIO] Erreur :", erreur)\n                continue'
    if source.count(old)!=2:
        raise ValueError("Deux gestionnaires d'erreurs audio attendus.")
    source=source.replace(old,'                print("[AUDIO]", type(erreur).__name__)\n                afficher_et_prononcer(_wp7.audio_failure(session))\n                continue')
    one('            print("[ERREUR]", type(erreur).__name__, str(erreur))',
        '            print("[ERREUR]", type(erreur).__name__)')
    ast.parse(source)
    return source

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--apply",action="store_true")
    args=parser.parse_args()
    p=Path("app.py")
    source=p.read_text(encoding="utf-8-sig")
    updated=patch(source)
    if updated==source:
        print("[WP7] Déjà installé; aucune modification.")
        return
    if not args.apply:
        print("[WP7] Prévisualisation OK; app.py non modifié.")
        return
    backup=p.with_name("app.py.bak_wp7_"+datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    backup.write_bytes(p.read_bytes())
    temp=p.with_name("app.py.wp7.tmp")
    temp.write_text(updated,encoding="utf-8")
    temp.replace(p)
    print("[WP7] Installation OK; sauvegarde :",backup)

if __name__=="__main__":
    main()
