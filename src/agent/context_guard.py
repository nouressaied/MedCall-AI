"""WP6 - gestion sûre des interruptions, références et clarifications répétées.

Ne consulte ni ne modifie SQLite et n'appelle aucun LLM.
WP5 neuronal et transfert réel restent des travaux distincts.
"""
import re
import unicodedata


def norm(text):
    text = unicodedata.normalize('NFD', str(text or '').casefold())
    return ' '.join(re.sub(r'[^a-z0-9 ]+', ' ', ''.join(c for c in text if not unicodedata.combining(c))).split())


def classify_information_interruption(text):
    t = norm(text)
    from src.agent.conversation_v3 import fasting_question
    if fasting_question(text):
        return 'EXAM_INFO'
    # Une question sur les documents ou la préparation concerne le RAG examen.
    if re.search(r'\b(?:quels? documents?|pieces? a apporter|ordonnance|preparation|a jeun|deroul(?:e|ement)|comment se passe|comment se deroule|contre indications?|consignes?|duree|combien de temps dure|combien dure|combien de temps prend|combien de temps faut il|jeuner)\b', t):
        if re.search(r'\b(?:rendez vous|rdv)\b', t) and not re.search(r'\b(?:examen|irm|scanner|radio|echographie|mammographie)\b', t):
            return 'GENERAL_INFO'
        return 'EXAM_INFO'
    if re.search(r'\b(?:adresse|parking|tarifs?|prix|paiement|horaires? d ouverture|heures? d ouverture)\b', t):
        return 'GENERAL_INFO'
    return None


def refers_to_previous_doctor(text):
    t = norm(text)
    return bool(re.search(r'\b(?:il|elle|ce medecin|ce docteur|le docteur|le medecin)\b', t)
                and re.search(r'\b(?:disponib|libre|horaire|travaille|present|consulte)\w*\b', t))


def cannot_answer_clarification(text):
    t = norm(text)
    return bool(re.search(r'\b(?:je ne sais pas|je sais pas|aucune idee|je n en sais rien|je vous ai deja dit|je te l ai deja dit|je ne connais pas|j ignore)\b', t))


def clarification_response(text, previous_count):
    """Préserver l'examen non confirmé. Ne jamais deviner l'anatomie."""
    if not cannot_answer_clarification(text):
        return None
    if previous_count >= 1 or 'deja dit' in norm(text):
        return ("Je comprends que vous ne connaissez pas la région anatomique indiquée. "
                "Je ne peux pas choisir l'examen à votre place. "
                "Vous pouvez consulter votre ordonnance ou contacter le secrétariat "
                "pour vérifier l'examen prescrit. Souhaitez-vous arrêter cette demande ?")
    return ("Ce n'est pas grave si vous ne savez pas. "
            "La région à examiner figure normalement sur votre ordonnance. "
            "Pouvez-vous la consulter ? Sinon, je peux vous orienter vers le secrétariat.")
