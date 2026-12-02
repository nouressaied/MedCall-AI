"""Détecteur lexical explicable ; aucune inférence de diagnostic médical."""
import re
import unicodedata


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", (text or "").lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip()

# Indices visant le dialogue avec le système, et non un médecin ou l'état du patient.
DIRECT = [
    r"\bvous (ne |n')?(comprenez|ecoutez|repondez|suivez) (pas|jamais|rien)",
    r"\b(tu|vous) (me )?repet(ez|es|e) (toujours|encore|la meme)",
    r"\b(arretez|arrete|cessez|cesse) de (me )?(repeter|redemander)",
    r"\b(j[e']? (vous |te )?(ai )?deja (dit|repondu|explique|donne))",
    r"\b(c'est|c est|ca|cela) (la |une )?(troisieme|quatrieme|cinquieme|enieme) fois",
    r"\b(ca suffit|cela suffit|j'en ai marre|j en ai marre)\b",
    r"\b(votre|ce) (assistant|systeme|robot|chatbot|application) (ne |n')?(marche|fonctionne|comprend) (pas|jamais|rien)",
    r"\b(inutile|incompetent|nul|insupportable|inefficace) (ce |votre )?(robot|assistant|systeme|chatbot)\b",
    r"\b(pourquoi|comment) (vous|tu) (me )?(redemandez|repetez)\b",
    r"\bvous me faites perdre (mon |du )?temps\b",
]

# MEDCALL_WP5_CONTEXT_GUARDS_V1

DIRECT.extend([
    r"\bje vous (?:l'ai|ai) deja (?:dit|repondu|explique)\b",
    r"\bje vous ai deja pose (?:cette|la meme) question\b",
    r"\bcombien de fois dois.je (?:encore )?(?:vous )?(?:le )?repeter\b",
    r"\bvous ne m'ecoutez pas\b",
    r"\bje perds mon temps avec (?:ce|votre) (?:systeme|assistant|robot)\b",
    r"\bvous me posez toujours les memes questions\b",
])

NEUTRAL_ADMIN = [
    r"(?:est ce que )?(?:vous disposez|disposez vous|vous avez|avez vous) (?:d un |d une |un |une )?(?:parking|stationnement)(?: pour les patients)?",
    r"(?:est ce que )?(?:vous acceptez|acceptez vous|vous prenez|prenez vous) (?:la |le |les )?(?:carte bancaire|cartes bancaires|paiements? par carte bancaire|especes|cheques)",
    r"(?:puis je|peut on) (?:payer|regler) (?:par carte(?: bancaire)?|en especes|par cheque)",
    r"(?:quels sont vos horaires|quelles sont vos heures d ouverture)(?: le samedi| le dimanche)?",
    r"(?:ou puis je|ou peut on) (?:garer (?:ma|la) voiture|stationner)",
]

POLITE_REPEAT = [
    r"(?:pouvez vous|pourriez vous|vous pouvez) (?:me )?repeter(?: s il vous plait)?",
    r"(?:pouvez vous|pourriez vous) (?:me )?redire(?: cela| ca)?(?: s il vous plait)?",
    r"(?:pardon|excusez moi) (?:pouvez vous|pourriez vous) repeter",
]

EXAM_CORRECTION = [
    r"ce n est pas (?:une?|le|la) (?:irm|scanner|radiographie|radio|echographie) c est (?:une?|le|la) (?:irm|scanner|radiographie|radio|echographie)",
    r"non c est (?:une?|le|la) (?:irm|scanner|radiographie|radio|echographie)",
]


def neutral_context_signals(text):
    t = normalize(text)
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()

    t = re.sub(r"^(?:bonjour|bonsoir)\s+", "", t)
    t = re.sub(r"\s+(?:merci|s il vous plait)$", "", t)

    return {
        "neutral_admin": any(
            re.fullmatch(p, t) for p in NEUTRAL_ADMIN
        ),
        "polite_repeat": any(
            re.fullmatch(p, t) for p in POLITE_REPEAT
        ),
        "exam_correction": any(
            re.fullmatch(p, t) for p in EXAM_CORRECTION
        ),
    }


NEGATIVE_OTHER = [
    r"\b(mon|le|ce) medecin\b", r"\bresultats? (d'analyse|d'examen)\b",
    r"\bmalade\b", r"\bmal au\b", r"\binquiet", r"\banxieu", r"\bangoiss",
    r"\bpeur\b", r"\bhopital\b", r"\bma douleur\b",
]
PLAIN_REFUSAL = [
    r"\baucun(?:e)? (?:de ces |des )?(?:horaires|creneaux|dates|propositions) (?:proposes )?ne me convient(?:nent)?\b",
    r"\b(?:ces|les) (?:horaires|creneaux|dates) ne me conviennent pas\b",
    r"\b(?:je prefere|je voudrais) (?:une autre date|un autre horaire|la semaine prochaine)\b",
    r"\b(?:non merci|ce creneau ne m'arrange pas)\b",
]
UNCERTAIN = [r"\bje ne sais pas\b", r"\bje suis perdu", r"\bje ne comprends pas quel", r"\bj'hesite\b"]

POLITE_CORRECTION = [
    # MEDCALL_POLITE_FIX_V3
    r"^non(?:[\s,]+non)*[\s,]+pardon[\s,]+je voulais\b.+",
    r"^non(?:[\s,]+non)*[\s,]+je voulais\b.+",
    r"^non[\s,]+excusez[- ]moi[\s,]+je voulais\b.+",
    r"^desole[e]?[\s,]+je voulais\b.+",

    r"^non,? je voulais (?:plutot )?(?:le|la|l')? ?"
    r".+?(?:,? merci)?[.!]?$",
    r"^pardon,? je voulais .+",
    r"^excusez-moi,? (?:je voulais|c'est) .+",
    r"^je me suis trompe,? .+",
]

# MEDCALL_WP5_WP6_FINAL_FIX_20261119
# Réponses fermées : aucune preuve de frustration à elles seules.
def _short_acknowledgement(text):
    t = normalize(text)
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return bool(re.fullmatch(
        r"(?:oui|oui merci|oui exactement|oui tout a fait|oui je confirme|"
        r"exactement|tout a fait|absolument|d accord|ok|okay|"
        r"c est bien ca|c est bien cela|je confirme|je valide|"
        r"oui c est bien ca|oui c est bien cela|"
        r"oui je confirme mon rendez vous|"
        r"oui je confirme ce rendez vous|"
        r"je confirme mon rendez vous|"
        r"je confirme ce rendez vous)", t
    ))


def lexical_signals(text: str, previous_assistant: str = "", repeated_question: bool = False) -> dict:
    t = normalize(text)
    hits = [pattern for pattern in DIRECT if re.search(pattern, t)]
    other = any(re.search(p, t) for p in NEGATIVE_OTHER)
    unsure = any(re.search(p, t) for p in UNCERTAIN)
    # 'je ne sais pas' seul est une incertitude; répété avec un reproche, il devient frustration.
    score = 0.0
    if hits:
        score = min(0.96, 0.72 + 0.09 * (len(hits) - 1))
    if repeated_question and ("encore" in t or "deja" in t or "trois fois" in t):
        score = max(score, 0.86)
    if not hits and other:
        score = 0.0
    if not hits and unsure:
        score = 0.0
    if not hits and not repeated_question and re.search(r"\b(enerve|furieux|colere|frustre)\b", t):
        score = 0.0  # cible ambiguë : laisse le modèle et le contexte décider
    plain_refusal = (any(re.search(p, t) for p in PLAIN_REFUSAL)
                    and not hits and not repeated_question)
    polite_correction = (
    any(re.search(p, t) for p in POLITE_CORRECTION)
    and not hits
    and not repeated_question)

    short_acknowledgement = _short_acknowledgement(text) and not hits

    # MEDCALL_WP5_REPETITION_FATIGUE_V2
    fatigue_context = bool(
        repeated_question
        and re.search(
            r"^je suis (?:vraiment |tres )?"
            r"(?:fatigu\w*|epuis\w*|lass\w*)\s+",
            normalize(text)
        )
        and re.search(
            r"\b(?:tout recommencer|tout reprendre|"
            r"repeter mes reponses|redire mes informations|"
            r"reexpliquer ma demande|"
            r"repeter les memes informations)\b",
            normalize(text)
        )
    )

    if fatigue_context:
        score = max(score, 0.72)

    context = neutral_context_signals(text)

    allow_guard = (
        not hits
        and not repeated_question
        and score == 0.0
    )

    # MEDCALL_WP5_POLITE_REPEAT_CONTEXT_V2
    context = {
        key: bool(
            value
            and (
                allow_guard
                or (
                    key == "polite_repeat"
                    and not hits
                    and score == 0.0
                )
            )
        )
        for key, value in context.items()
    }

    return {**context, "polite_correction": polite_correction,"plain_refusal": plain_refusal, "short_acknowledgement": short_acknowledgement, "score": round(score, 4), "rule_hits": len(hits), "uncertain": unsure,
            "other_target": other, "explicit_system": bool(hits)}
