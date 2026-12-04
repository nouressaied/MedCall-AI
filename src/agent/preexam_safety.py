"""Fixed educational pre-exam script for new bookings; no clinical clearance.
No LLM, no database, no persistence of answers. State lives in one call only.
"""
from src.agent.confirmation import normaliser
import re

KEY = '_preexam_safety'
ACTIVE = {'EXAM_CONFIRMED', 'SLOT_SELECTED', 'AWAITING_CONFIRMATION'}
QUESTIONS = {
    'MRI_DEVICE': 'Avant de poursuivre, portez-vous un stimulateur cardiaque ?',
    'STAFF_PRECAUTION': 'Y a-t-il une information de sécurité que vous souhaitez signaler au personnel avant cet examen ?',
}
NEGATIVE = {'non', 'non non', 'non je n en ai pas', 'non je n en porte pas', 'non aucun', 'non aucune'}

# Whole-utterance patterns, never a substring search or a blanket "non ...".
# Additional formulations are restricted to the question currently being asked.
_STAFF_NEGATIVE = re.compile(
    r"(?:non )?(?:j en ai (?:aucun|aucune|pas)|je n en ai (?:aucun|aucune|pas)|"
    r"je n ai (?:rien|aucune information(?: de securite)?)(?: a signaler)?|"
    r"j ai rien a signaler|rien a signaler|aucune information(?: de securite)?(?: a signaler)?|"
    r"aucun(?:e)?|non)(?: merci| s il vous plait)?"
)
_MRI_NEGATIVE = re.compile(
    r"(?:non )?(?:je n en porte pas|j en porte pas|je n en ai pas|j en ai pas|"
    r"je ne porte (?:pas de|aucun) stimulateur(?: cardiaque)?|"
    r"je n ai (?:pas de|aucun) stimulateur(?: cardiaque)?|non)(?: merci| s il vous plait)?"
)

def negative_form(text, session):
    n = normaliser(text)
    if n in NEGATIVE:
        return True
    g = matching(session)
    if not g or g.get('done'):
        return False
    q = g['questions'][g['index']]
    pattern = _MRI_NEGATIVE if q == 'MRI_DEVICE' else _STAFF_NEGATIVE if q == 'STAFF_PRECAUTION' else None
    return bool(pattern and pattern.fullmatch(n))


def enabled(session):
    return bool(session is not None and session.get('_preexam_enabled'))

def current(session):
    if not enabled(session) or session.get('_existing_v4') or session.get('cancellation'):
        return None, None
    d = session.get('booking')
    m = getattr(d, 'memoire', None)
    if getattr(m, 'booking_state', None) not in ACTIVE or not getattr(m, 'exam_id', None):
        return None, None
    return d, m

def matching(session):
    d, m = current(session)
    g = session.get(KEY)
    return g if d is not None and isinstance(g, dict) and g.get('booking') is d and g.get('exam_id') == m.exam_id else None

def passed(session, dialogue=None):
    g = matching(session)
    return bool(g and g.get('done') and (dialogue is None or g['booking'] is dialogue))

def pending(session):
    g = matching(session)
    return bool(g and not g.get('done'))

def question(session):
    g = matching(session)
    session['_wp7_status'] = 'PREEXAM_SAFETY_REQUIRED'
    session['_wp7_route'] = 'NEW_APPOINTMENT'
    session['_wp7_exam'] = g['exam_id']
    return QUESTIONS[g['questions'][g['index']]]

def begin(session, deferred=None):
    d, m = current(session)
    if d is None:
        return None
    label = normaliser(' '.join(str(getattr(m, k, '') or '') for k in ('modality', 'exam_name')))
    questions = ('MRI_DEVICE', 'STAFF_PRECAUTION') if re.search(r'\b(?:irm|mri|resonance magnetique)\b', label) else ('STAFF_PRECAUTION',)
    session[KEY] = {'booking': d, 'exam_id': m.exam_id, 'questions': questions,
                    'index': 0, 'done': False, 'deferred': deferred}
    session.pop('_wp2_temporal_pending', None)
    return question(session)

def after_core(session, answer):
    if not enabled(session):
        return answer
    d, m = current(session)
    if d is None:
        session.pop(KEY, None)
        return answer
    if session.get('_wp7_route') == 'HUMAN_TRANSFER' or (session.get('_wp7') or {}).get('phase') in {'TRANSFERRED', 'CLOSED'}:
        return answer
    if not matching(session):
        return begin(session, answer)
    return answer

def negative(text, session):
    if not negative_form(text, session):
        return False
    if not session.get('_wp2_from_audio'):
        return True
    original = session.get('_preexam_original_transcript', '')
    n = normaliser(text)
    if not negative_form(original, session) or n != normaliser(original):
        return False
    words = session.get('_wp2_stt_words') or []
    scores = []
    for w in words:
        if isinstance(w, dict) and normaliser(w.get('word', '')) == 'non':
            try:
                scores.append(float(w['probability']))
            except (KeyError, ValueError, TypeError):
                return False
    if scores and all(.80 <= x <= 1 for x in scores):
        return True
    # Experimental fallback: a self-contained negative clause, not merely
    # an isolated low-confidence "non". Never infer an omitted negation.
    g = matching(session)
    if not g or g.get('done'):
        return False
    q = g['questions'][g['index']]
    pattern = _MRI_NEGATIVE if q == 'MRI_DEVICE' else _STAFF_NEGATIVE if q == 'STAFF_PRECAUTION' else None
    clause = n.removeprefix('non ')
    if not pattern or not pattern.fullmatch(clause) or not re.search(r'\b(?:pas|rien|aucun|aucune)\b', clause):
        return False
    tokens = []
    try:
        for w in words:
            p = float(w['probability'])
            if not 0 <= p <= 1:
                return False
            tokens.extend((t, p) for t in normaliser(w['word']).split())
    except (KeyError, TypeError, ValueError):
        return False
    if ' '.join(t for t, p in tokens) != n:
        return False
    if tokens and tokens[0][0] == 'non':
        tokens = tokens[1:]
    # The leading subject pronoun alone cannot change polarity. All other
    # words of the independently negative clause must meet the same 80% gate.
    if tokens and tokens[0][0] in {'j', 'je'}:
        tokens = tokens[1:]
    return bool(tokens and all(.80 <= p <= 1 for t, p in tokens))


def retry_uncertain_negative(text, session):
    """One retry per question; never accept an unverified negative."""
    g = matching(session)
    if not g or g.get('done') or not session.get('_wp2_from_audio'):
        return None
    # 'No' is a possible French STT error, not a verified negative.
    def retry_form(value):
        return negative_form(value, session) or normaliser(value) in {'no', 'no no'}
    if not retry_form(text) or not retry_form(session.get('_preexam_original_transcript', '')):
        return None
    if g.get('negative_retry_index') == g['index']:
        return None
    g['negative_retry_index'] = g['index']
    return ('Je n’ai pas bien entendu votre réponse. ' + question(session) +
            ' Répondez par une phrase complète en précisant votre situation.')


def accept_negative(session):
    g = matching(session)
    g['index'] += 1
    if g['index'] < len(g['questions']):
        return question(session)
    g['done'] = True
    deferred = g.pop('deferred', None)
    session['_wp7_status'] = 'PREEXAM_SCRIPT_COMPLETED'
    if deferred:
        return 'Merci. ' + deferred
    # Recovery of a session with missing questionnaire state: never silently
    # resume an old final confirmation or an old selection.
    d, m = current(session)
    m._invalider_creneau()
    m.date = m.time = None
    d.creneaux_proposes.clear()
    if hasattr(d, '_clear_relative_calendar'):
        d._clear_relative_calendar()
    return 'Merci. Reprenons la réservation. Quel jour vous conviendrait ?'
