"""Candidate WP2/WP3: deterministic, no I/O, no additional model."""
import re
import unicodedata

def norm(s):
    return ''.join(c for c in unicodedata.normalize('NFD', s.lower()) if unicodedata.category(c) != 'Mn')


def adapt_v3(fr, en):
    f = norm(fr)
    out = en
    rules = []
    def apply(pattern, replacement, label):
        nonlocal out
        new = re.sub(pattern, replacement, out, flags=re.I)
        if new != out:
            out = new
            rules.append(label)
    nonmedical = re.search(r'\b(?:documents?|codes?[ -]barres?|ordinateur|informatique|logiciel|numeris\w*|imprimante|bureau|cadeau|acheter|repar\w*|pixels?)\b', f)
    medical = re.search(r'\b(?:poumons?|pulmonaire|crane|cranien\w*|renal\w*|reins?|hanche|abdomin\w*|foie|sinus|thorax|thorac\w*|rachis|cervical\w*|cheville|genou|epaule|bassin|pelvi\w*|cerveau|cerebral\w*|lombair\w*|medecin|prescri\w*|examen|injection|irm|echograph\w*|radiograph\w*)\b', f)
    if not nonmedical and medical and len(re.findall(r'\bscanner\b', f)) == 1 and not re.search(r'\b(?:CT|computed tomography)\b', out, re.I) and len(re.findall(r'\b(?:scanner|scan)\b', out, re.I)) == 1:
        # In multi-modality sentences only replace the explicit noun scanner, not generic scan.
        competing = re.search(r'\b(?:irm|echograph\w*|radiograph\w*|mammograph\w*)\b', f)
        if not competing:
            apply(r'\b(?:scanner|scan)\b', 'CT scan', 'CT_MEDICAL_CONTEXT')
        else:
            apply(r'\bscanner\b', 'CT scan', 'CT_EXPLICIT_NOUN')
    if re.search(r'\b(?:radiographie|radio)\s+du\s+bassin\b', f) and not re.search(r'\b(?:piscine|aquatique)\b', f):
        apply(r'\b(x[ -]?rays?|radiographs?)\s+(?:of|from)\s+the\s+(?:pool|basin)\b', r'\1 of the pelvis', 'PELVIS_CONTEXT')
        apply(r'\b(?:pelvis|pool|basin) radio\b', 'pelvic X-ray', 'PELVIS_RADIO')
    if re.search(r'\bproduit\s+de\s+contraste\b', f) and not nonmedical and re.search(r'\b(?:examen|injection|inject\w*|allerg\w*|refus\w*|scanner|irm|medical\w*|necessaire|obligatoire)\b', f):
        apply(r'\bcontrast product\b', 'contrast agent', 'CONTRAST_MEDICAL_CONTEXT')
    # Only one source clock and one output clock; no existing qualifier or other clock language.
    clocks = re.findall(r'\b(\d{1,2})\s*(?:heures?\b|h\b)(?:\s*(\d{2})\b)?', f)
    if len(clocks) == 1:
        h, m = int(clocks[0][0]), int(clocks[0][1] or 0)
        if 13 <= h <= 23 and 0 <= m <= 59 and len(re.findall(r'\b\d{1,2}:\d{2}\b', out)) == 1 and not re.search(r'\b(?:[ap]\.?\s*m\.?|morning|afternoon|evening|night|noon|midnight|o[’\']clock)\b', out, re.I):
            apply(rf'\b{h-12}:{m:02d}\b', f'{h-12}:{m:02d} PM', 'PM_SINGLE_CLOCK')
    return out, rules


# Anchored single-intent questions; mixed requests deliberately fall back.
MIXED = re.compile(r"\b(?:et|puis|ensuite|mais|and|then|but|annul\w*|cancel\w*|reporter|reschedule|deplacer|modifier|interpret\w*|diagnos\w*|traitement|treatment|urgence|emergency)\b")
REPORT = re.compile(r"^(?:bonjour[, ]+)?(?:puis je|est ce que je peux|je peux|quand puis je|quand est ce que je peux|ou puis je|comment puis je) (?:venir )?(?:recuperer|retirer|chercher) (?:mon|mes|un|le|les) (?:compte[s]? rendu[s]?|resultats?)(?: (?:de mon examen|sans rendez vous|sans rdv|au secretariat|au centre))*$")
MODALITY = r"(?:irm|radio(?:graphie)?|scanner|echographie|mammographie)"
DURATION = re.compile(r"^(?:combien de temps dure|quelle est la duree de) (?:la |le |l |un |une |du |de la |d )?"+MODALITY+r"\b(?:[ a-z0-9]+)?$")
BOOK = re.compile(r"^(?:pouvez vous|pourriez vous|est ce que vous pouvez) programmer (?:une?|mon|ma|le|la) "+MODALITY+r"\b(?:[ a-z0-9]+)?$")
BLOCK = re.compile(r"\b(?:disponib\w*|creneaux?|horaires?|attente|avant|apres|sans|pas|jamais|ne|non|duree|temps|ordinateur|logiciel|appareil|repar\w*|machine|protocole|programmer|rendez vous|rdv)\b")

def targeted_intent(fr):
    f = ' '.join(re.sub(r'[^\w\s]', ' ', norm(fr)).split())
    if REPORT.fullmatch(f): return 'GENERAL_INFO', 'REPORT_PICKUP_FR'
    if MIXED.search(f): return None
    if DURATION.fullmatch(f) and not BLOCK.search(re.sub(r'^(?:combien de temps dure|quelle est la duree de) ', '', f)):
        return 'EXAM_INFO', 'EXAM_DURATION_FR'
    if BOOK.fullmatch(f) and not BLOCK.search(re.sub(r'^.*? programmer ', '', f)):
        return 'BOOK_APPOINTMENT', 'PROGRAM_EXAM_FR'
    return None

def resolve_candidate(fr, resolution):
    # Never override an existing explicit context rule.
    if resolution.get('decision') != 'XLM_ROBERTA': return resolution
    match = targeted_intent(fr)
    if not match: return resolution
    intent, rule = match
    return {**resolution, 'intent':intent, 'decision':'CONTEXT_RULE', 'rule':rule, 'clarification_recommandee':False}
