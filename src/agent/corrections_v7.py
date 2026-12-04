"""Corrections du récapitulatif avant création. Aucun accès SQL direct."""
import re
from src.agent.conversation_v3 import correction_target, norm, new_booking_abandon, requested_date_change, name_hypothesis

FIELDS = {'nom':'name','prenom':'name','nom et prenom':'name','date':'date','jour':'date',
          'heure':'time','horaire':'time','creneau':'time','examen':'exam','cote':'exam'}


def handle_correction(dialogue, text):
    from src.agent.booking_dialogue import _extraire_heure_demandee
    from src.agent.confirmation import decision_confirmation
    m = dialogue.memoire
    assert m.booking_state == 'AWAITING_CONFIRMATION'
    target = correction_target(text)
    t = norm(text)
    if getattr(dialogue, '_v7_choose_field', False):
        target = target or FIELDS.get(re.sub(r'^(?:le|la|l|mon|ma) ', '', t))
        if getattr(dialogue, '_v9_field_hint', None) == 'name':
            if decision_confirmation(text, 'general') == 'YES':
                target = 'name'
            dialogue._v9_field_hint = None
        if new_booking_abandon(text):
            dialogue._v7_choose_field = False
            dialogue._v7_reuse_name = False
            m.cancel_pending_booking(); dialogue.creneaux_proposes.clear()
            return dialogue._rep('CANCELLED', 'D’accord, aucun rendez-vous n’a été enregistré.')
    if target not in {'name','date','time','exam'}:
        dialogue._v7_choose_field = True
        dialogue._v9_clarifications = getattr(dialogue, '_v9_clarifications', 0) + 1
        if name_hypothesis(text):
            dialogue._v9_field_hint = 'name'
            return dialogue._rep('CONFIRMATION_REQUIRED', 'Souhaitez-vous corriger votre nom ?')
        if dialogue._v9_clarifications == 1:
            answer = 'Quelle information souhaitez-vous corriger : le nom, la date, l’heure ou l’examen ? Si vous souhaitez abandonner, dites « annulez ».'
        elif dialogue._v9_clarifications % 2 == 0:
            answer = 'Quelle information souhaitez-vous modifier ? Dites par exemple « le nom » ou « la date ».'
        else:
            answer = 'Quelle information est incorrecte ? Votre demande est toujours en attente.'
        return dialogue._rep('CONFIRMATION_REQUIRED', answer)
    dialogue._v7_choose_field = False
    dialogue._v9_field_hint = None
    dialogue._v9_clarifications = 0
    if target == 'name':
        dialogue._v7_reuse_name = False
        m.patient_name = None
        m.booking_state = 'SLOT_SELECTED'
        return dialogue._rep('PATIENT_NAME_REQUIRED', 'Excusez-moi. Pouvez-vous me redonner votre nom et prénom ? Vous pouvez aussi les saisir au clavier.')
    # Invalidate the old selection BEFORE asking or searching. A subsequent yes
    # cannot confirm the stale slot. The patient name is retained for a fresh recap.
    dialogue._v7_reuse_name = bool(m.patient_name)
    m._invalider_creneau()
    dialogue.creneaux_proposes.clear()
    if hasattr(dialogue, '_clear_relative_calendar'):
        dialogue._clear_relative_calendar()
        dialogue._rejected_week_slots.clear()
    prefs = getattr(dialogue, 'preferences', None)
    if target == 'exam':
        m._invalider_examen()
        m.modality = m.anatomy = m.laterality = None
        return dialogue._rep('EXAM_REQUIRED', 'Quel examen souhaitez-vous à la place ? Je vérifierai les disponibilités pour ce nouvel examen.')
    m.time = None
    if prefs:
        prefs.apres = prefs.avant = prefs.periode = None
    if target == 'date':
        m.date = None
        if prefs:
            prefs.date = prefs.week_scope = None
        requested = requested_date_change(text)
        if requested:
            from src.agent.existing_v4 import date_input
            day = date_input(requested)
            if day:
                m.date = day
                m.time = _extraire_heure_demandee(requested)
                if prefs:
                    prefs.update(requested)
                    prefs.date = day
                return dialogue._rechercher()
            return dialogue._rep('DATE_CLARIFICATION_REQUIRED', 'Pouvez-vous préciser la nouvelle date complète ?')
        return dialogue._rep('DATE_PREFERENCE_REQUIRED', 'Bien sûr. Quelle nouvelle date vous conviendrait ?')
    if prefs:
        prefs.date = m.date
    hour = _extraire_heure_demandee(text)
    if hour and m.date:
        m.time = hour
        return dialogue._rechercher()
    if m.date:
        return dialogue._rechercher()
    return dialogue._rep('DATE_PREFERENCE_REQUIRED', 'Quelle date et quel horaire souhaitez-vous ?')
