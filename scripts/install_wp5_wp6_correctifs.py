"""Correctif ciblé WP5/WP6 pour MedCall-AI, idempotent, avec sauvegardes.
Exécuter depuis la racine du projet : python -m scripts.install_wp5_wp6_correctifs --apply
"""
import argparse
import ast
import shutil
from pathlib import Path

FILES = (
    'src/frustration/lexical_detector.py',
    'src/frustration/hybrid_detector.py',
    'src/agent/conversation_state.py',
    'src/agent/smart_booking_dialogue.py',
)
MARK = '# MEDCALL_WP5_WP6_FINAL_FIX_20261119'


def patch_lexical(source):
    if MARK in source: return source
    anchor='def lexical_signals('
    if source.count(anchor)!=1: raise ValueError('lexical_signals introuvable')
    source=source.replace(anchor, '# MEDCALL_WP5_WP6_FINAL_FIX_20261119\n# Réponses fermées : aucune preuve de frustration à elles seules.\ndef _short_acknowledgement(text):\n    t = normalize(text)\n    t = re.sub(r"[^a-z0-9\\s]", " ", t)\n    t = re.sub(r"\\s+", " ", t).strip()\n    return bool(re.fullmatch(\n        r"(?:oui|oui merci|oui exactement|oui tout a fait|oui je confirme|"\n        r"exactement|tout a fait|absolument|d accord|ok|okay|"\n        r"c est bien ca|c est bien cela|je confirme|je valide|"\n        r"oui c est bien ca|oui c est bien cela)", t\n    ))\n\n\n'+anchor,1)
    import re
    # Supporte les versions V2 et les ajouts manuels (polite_correction).
    # Injection avant le return effectif de lexical_signals, pas une ligne exacte.
    tree=ast.parse(source)
    fn=next((n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='lexical_signals'),None)
    returns=[n for n in ast.walk(fn) if isinstance(n,ast.Return) and isinstance(n.value,ast.Dict)] if fn else []
    if len(returns)!=1:raise ValueError('retour lexical_signals non identifiable sans ambiguïté')
    ret=returns[0]
    lines=source.splitlines(keepends=True)
    i=ret.lineno-1
    indent=lines[i][:len(lines[i])-len(lines[i].lstrip())]
    lines.insert(i,indent+'short_acknowledgement = _short_acknowledgement(text) and not hits\n')
    source=''.join(lines)
    key='"plain_refusal": plain_refusal'
    if source.count(key)!=1:raise ValueError('clé plain_refusal introuvable ou multiple')
    source=source.replace(key,key+', "short_acknowledgement": short_acknowledgement',1)
    return source


def patch_hybrid(source):
    if MARK in source:return source
    import re
    pattern=r'(?m)^        if lex\.get\("plain_refusal"\)(?: or lex\.get\("polite_correction"\))?(?: or lex\.get\("short_acknowledgement"\))?:'
    if len(re.findall(pattern,source))!=1:raise ValueError('garde refus WP5 introuvable')
    source=re.sub(pattern, '        # MEDCALL_WP5_WP6_FINAL_FIX_20261119\n        # Confirmation brève : neutralité si aucun reproche explicite.\n        if lex.get("plain_refusal") or lex.get("polite_correction") or lex.get("short_acknowledgement"):',source,count=1)
    # Preserve the existing polite_correction_guard added by the user.
    source=source.replace('"plain_refusal_guard": bool(lex.get("plain_refusal")),', '"plain_refusal_guard": bool(lex.get("plain_refusal")),\n            "short_acknowledgement_guard": bool(lex.get("short_acknowledgement")),', 1)
    return source


def patch_calendar(source):
    if MARK in source:return source
    anchor='        if re.search(r"\\b(?:reste de la semaine|'
    if source.count(anchor)!=1:raise ValueError('ancre calendrier introuvable')
    addition='''        # MEDCALL_WP5_WP6_FINAL_FIX_20261119
        # Groupes : « sauf lundi et samedi », « sauf lundi, mardi et samedi ».
        # Ne pas inventer des exclusions sans mot négatif explicite.
        _jour_pat = r"(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)"
        _group = re.search(
            rf"\\b(?:sauf|excepte|hormis|eviter|exclure|pas)\\s+(?:le\\s+)?"
            rf"({_jour_pat}(?:\\s*(?:,|et|ou)\\s*(?:le\\s+)?{_jour_pat})+)", t
        )
        if _group:
            for _name in re.findall(_jour_pat, _group.group(1)):
                self.excluded_weekdays.add(jours[_name])
'''
    source=source.replace(anchor, addition+anchor,1)
    return source


def patch_booking(source):
    if MARK in source:return source
    anchor='    def repondre(self, texte):'
    if source.count(anchor)!=1:raise ValueError('point insertion dialogue introuvable')
    addition='''    # MEDCALL_WP5_WP6_FINAL_FIX_20261119
    def _corriger_lateralite_avant_confirmation(self, texte):
        """Corrige seulement droite/gauche; revalide le nouvel examen via WP4.

        Si l'examen corrigé est absent ou ambigu, demande un nouvel examen
        sans conserver une latéralité erronée. Ne réserve jamais de créneau.
        """
        n = _norm(texte)
        if self.memoire.booking_state != 'EXAM_TO_CONFIRM':
            return None
        if not re.search(r"\\b(?:non|pardon|excusez moi|je voulais|plutot|en fait)\\b", n):
            return None
        sides = set()
        if re.search(r"\\b(?:droit|droite)\\b", n): sides.add('droite')
        if re.search(r"\\b(?:gauche)\\b", n): sides.add('gauche')
        if len(sides) != 1:
            return None
        side = sides.pop()
        old_side = getattr(self.memoire, 'laterality', None)
        if side == old_side:
            return None
        modality = getattr(self.memoire, 'modality', None)
        anatomy = getattr(self.memoire, 'anatomy', None)
        if not modality or not anatomy:
            return None
        from src.exams.matcher import rechercher_examen_par_entites
        entities = {"modality": modality, "anatomy": anatomy, "laterality": side,
                    "date": None, "time": None}
        query = f"{modality} du {anatomy} {side}"
        result = rechercher_examen_par_entites(entities, question=query)
        if result.get('status') != 'PENDING_CONFIRMATION' or not result.get('exam'):
            # Ne pas prétendre avoir validé une correction ambiguë.
            return self._rep('NEED_CLARIFICATION',
                'Je n’ai pas pu confirmer cette correction dans le catalogue. '
                'Pouvez-vous préciser le nom complet de l’examen sur votre ordonnance ?')
        exam = result['exam']
        self.creneaux_proposes.clear()
        self.preferences = CalendarPreferences()
        self.memoire.date = None
        self.memoire.time = None
        self.memoire.laterality = side
        self.memoire.set_exam(exam['exam_id'], exam['nom_examen'])
        return self._rep('EXAM_TO_CONFIRM',
            f"D'accord, vous souhaitez {self.memoire.exam_name}. C'est bien cela ?")

'''
    source=source.replace(anchor, addition+anchor,1)
    target='''    def repondre(self, texte):
'''
    inject='''    def repondre(self, texte):
        # Correction de latéralité prioritaire sur « non » qui réinitialise l'examen.
        if isinstance(texte, str):
            correction = self._corriger_lateralite_avant_confirmation(texte)
            if correction is not None:
                return correction
'''
    source=source.replace(target,inject,1)
    return source

PATCHES=dict(zip(FILES, (patch_lexical,patch_hybrid,patch_calendar,patch_booking)))


def apply(root, apply_changes):
    changed=[]
    for name,fn in PATCHES.items():
        path=root/name
        if not path.is_file():raise FileNotFoundError(f'Fichier requis absent: {path}')
        raw=path.read_text(encoding='utf-8')
        result=fn(raw)
        ast.parse(result,filename=name)
        if result!=raw:changed.append((path,raw,result))
    if not changed:
        print('[PATCH] Déjà installé ; rien à modifier.')
        return
    if not apply_changes:
        print('[PATCH] Prévisualisation OK :')
        for path,_,__ in changed:print('  ',path)
        print('Ajoutez --apply pour installer avec sauvegardes.')
        return
    # Sauvegarder tous les fichiers AVANT la première modification.
    for path,raw,_ in changed:
        backup=path.with_suffix(path.suffix+'.bak_wp5_wp6_final')
        if backup.exists():raise FileExistsError(f'Sauvegarde préexistante: {backup}')
    for path,raw,_ in changed:
        backup=path.with_suffix(path.suffix+'.bak_wp5_wp6_final')
        shutil.copy2(path,backup)
    try:
        for path,_,new in changed:path.write_text(new,encoding='utf-8')
    except Exception:
        for path,old,_ in changed:path.write_text(old,encoding='utf-8')
        raise
    print('[PATCH] Correctif installé sur',len(changed),'fichiers; sauvegardes créées.')
    print('[PATCH] app.py, modèles et data/database/medcall.db inchangés.')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    apply(Path.cwd(),args.apply)

if __name__=='__main__':main()
