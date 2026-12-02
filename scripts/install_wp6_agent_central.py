"""Installe WP6 central dans l'app.py EXISTANT sans toucher à SQLite.
Exécuter : python -m scripts.install_wp6_agent_central
"""
from pathlib import Path
from datetime import datetime
import ast
import shutil

START = '# WP6_CENTRAL_AGENT_BEGIN'
STOP = '# WP6_CENTRAL_AGENT_END'


def patch_app(source: str) -> str:
    if START in source:
        return source
    imp = 'from src.agent.booking_wp4_bridge import repondre_avec_secours_wp4\n'
    if source.count(imp) != 1:
        raise RuntimeError('Import du pont WP4 introuvable ou ambigu : installation annulée.')
    source = source.replace(imp, imp + 'from src.agent.agent_planner import CentralAgentPlanner\n'
                            + 'from src.agent.decision_validator import valider_plan_lecture\n', 1)
    anchor = '_AGENT_WP6 = MedCallOrchestrator('
    if source.count(anchor) != 1:
        raise RuntimeError('Orchestrateur WP6 introuvable : installation annulée.')
    pos = source.index('\n', source.index(anchor))
    source = (source[:pos] + '\n_CENTRAL_WP6 = CentralAgentPlanner(model="llama3.1:8b", timeout=12)\n'
              + source[pos:])
    old = '''def _repondre_booking_avec_trace(dialogue, texte):
    """Pont WP4 → réservation ; zéro ou un appel Ollama au maximum."""
    resultat, appels_wp4 = repondre_avec_secours_wp4(dialogue, texte)
    print("[WP4 LLM CALLS]", appels_wp4)
    # Les nouveaux RDV sont routés par WP3 sans LLM dans le plan WP6.
    print("[TOUR LLM CALLS]", appels_wp4)
    return resultat
'''
    if source.count(old) != 1:
        raise RuntimeError('Pont WP4 modifié ou introuvable : installation annulée.')
    new = '''# WP6_CENTRAL_AGENT_BEGIN

def _repondre_booking_avec_trace(dialogue, texte):
    """Décision AVANT outil + réponse métier validée. Jamais >1 appel LLM."""
    etat = dialogue.memoire.booking_state
    plan = _CENTRAL_WP6.plan(texte, "NEW_APPOINTMENT", booking_state=etat)
    controle = valider_plan_lecture(plan.as_dict())
    print("[AGENT CENTRAL JSON]", __import__("json").dumps(plan.as_dict(), ensure_ascii=False))
    print("[AGENT VALIDATION]", controle["reason"])
    if not controle["authorized"]:
        # Aucun effet de bord. Le dialogue historique reste un repli sûr.
        plan_calls = 0
    else:
        plan_calls = plan.llm_calls
    # Le WP4 ne doit pas faire un DEUXIÈME appel Ollama dans le même tour.
    # Pour les graphies à réparer, le planificateur s'abstient (0 appel),
    # et laisse le budget au secours WP4.
    if plan_calls:
        resultat, appels_wp4 = dialogue.repondre(texte), 0
    else:
        resultat, appels_wp4 = repondre_avec_secours_wp4(dialogue, texte)
    print("[WP4 LLM CALLS]", appels_wp4)
    print("[TOUR LLM CALLS]", plan_calls + appels_wp4)
    return resultat

# WP6_CENTRAL_AGENT_END
'''
    source = source.replace(old, new, 1)
    ast.parse(source)
    return source


def main():
    root = Path(__file__).resolve().parents[1]
    app = root / 'app.py'
    if not app.is_file():
        raise FileNotFoundError('Lancer cette commande depuis la racine MedCall-AI.')
    original = app.read_text(encoding='utf-8-sig')
    updated = patch_app(original)
    if updated == original:
        print('[WP6 INSTALL] Déjà installé, aucun changement.')
        return
    backup = root / ('app_backup_wp6_central_' + datetime.now().strftime('%Y%m%d_%H%M%S') + '.py')
    shutil.copy2(app, backup)
    app.write_text(updated, encoding='utf-8')
    print('[WP6 INSTALL] Agent central intégré à app.py')
    print('[WP6 BACKUP]', backup.name)
    print('[WP6 SQLITE] Aucun fichier de base de données touché.')


if __name__ == '__main__':
    main()
