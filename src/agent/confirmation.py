import re
import unicodedata


def normaliser(text):
    t = unicodedata.normalize("NFKD", str(text).casefold())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w\s]", " ", t).split())


YES = {
    "oui",
    "oui oui",
    "oui merci",
    "oui je confirme",
    "je confirme",
    "exactement",
    "c est exact",
    "c est bien ca",
    "c est ca",
    "oui c est ca",
    "oui c est bien ca",
    "tout a fait",
    "d accord",
    "bien sur",
    "volontiers",
    "oui je veux bien",
    "oui s il vous plait",
    "oui je suis d accord",
    "avec plaisir",
    "oui c est bien l examen que je souhaite effectuer",
    "oui c est bien cet examen",
    "oui c est le bon examen",
}

NO = {
    "non",
    "non non",
    "non merci",
    "finalement non",
    "je ne confirme pas",
    "non je ne confirme pas",
    "non ce n est pas ca",
    "non ce n est pas necessaire",
    "non je n en ai pas besoin",
}

TRANSFER_YES = {
    "oui je prefere parler au secretariat",
    "oui vous pouvez me transferer",
    "oui je souhaite etre transfere",
    "oui je souhaite etre transferee",
}

TRANSFER_NO = {
    "continuer",
    "pas maintenant",
    "non pas maintenant",
    "je prefere continuer",
    "non je prefere continuer",
    "je prefere continuer avec vous",
    "non je prefere continuer avec vous",
    "non je veux continuer avec vous",
    "non je souhaite continuer",
    "non merci je prefere continuer",
    "non je ne veux pas etre transfere",
    "non je ne veux pas etre transferee",
}

BOOKING_YES = {
    "oui s il vous plait",
    "oui",
    "oui oui",
    "oui je confirme",
    "je confirme",
    "oui je confirme le rendez vous",
    "je confirme le rendez vous",
    "oui je confirme mon rendez vous",
    "je confirme la reservation",
    "oui je confirme la reservation",
    "oui vous pouvez reserver",
    "vous pouvez reserver",
    "oui je valide le rendez vous",
    "oui je souhaite confirmer",
}

CANCELLATION_YES = {
    "oui",
    "oui je confirme",
    "je confirme",
    "oui je confirme l annulation",
    "je confirme l annulation",
    "oui annulez mon rendez vous",
    "oui je souhaite annuler mon rendez vous",
    "oui absolument je confirme",
}

MOVE_YES = {
    "oui", "oui oui", "oui je confirme", "je confirme", "oui absolument je confirme",
    "oui je confirme le changement", "je confirme le changement",
    "oui je confirme le deplacement", "je confirme le deplacement",
    "oui je confirme la modification", "je confirme la modification",
    "oui s il vous plait", "oui je valide ce changement",
}

CANCELLATION_NO = {
    "annuler la demande",
    "je veux garder mon rendez vous",
    "non je veux garder mon rendez vous",
    "je ne veux plus annuler",
    "non je ne veux pas annuler",
}


def decision_confirmation(text, context="general"):
    t = normaliser(text)

    if not t:
        return "UNKNOWN"

    if context == "transfer":
        if t == "no" or re.fullmatch(r"(?:non )?(?:je (?:veux|voudrais|souhaite|prefere) continuer|je continue|continuer)(?: avec (?:toi|vous))?", t):
            return "NO"
        if t in TRANSFER_NO:
            return "NO"
        if t in TRANSFER_YES:
            return "YES"

    if context == "cancellation":
        if t in CANCELLATION_NO:
            return "NO"
        if t in CANCELLATION_YES:
            return "YES"

    if context == "move":
        if t in MOVE_YES:
            return "YES"
        if t in CANCELLATION_NO or t in {"je ne veux plus modifier", "je ne veux plus deplacer"}:
            return "NO"

    if context == "booking" and t in BOOKING_YES:
        return "YES"

    if t in NO:
        return "NO"

    if re.search(
        r"\b(?:peut etre|je ne sais pas|je vais reflechir|"
        r"pas sur|pas sure|j hesite)\b", t
    ):
        return "UNKNOWN"

    if re.search(
        r"\b(?:mais|plutot|changer|modifier|decaler|"
        r"autre date|autre heure|autre creneau)\b", t
    ):
        return "CHANGE"

    if context in {"booking", "cancellation", "move"}:
        return "UNKNOWN"

    if t in YES:
        return "YES"

    return "UNKNOWN"


# MEDCALL_BOOKING_FLUIDITY_V2

YES.update({
    "oui parfaitement",
    "oui exactement",
    "oui absolument",
    "oui tout a fait",
    "oui c est bien cela",
    "oui c est exactement ca",
    "oui ca me convient",
    "oui ca me va",
    "cet horaire me convient",
    "ce creneau me convient",
    "oui c est bien cet examen que je souhaite",
})

BOOKING_YES.update({
    "oui je confirme ce rendez vous",
    "je confirme ce rendez vous",
    "je confirme mon rendez vous",
    "oui absolument je confirme",
    "oui je valide la reservation",
    "oui je confirme cette reservation",
    "oui je confirme cette demande",
    "oui je valide",
})
