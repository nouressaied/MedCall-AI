from src.frustration import WP5Detector
from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    confusion_matrix
)

detector = WP5Detector()

tests = [
    ("N01", "Est-ce que vous disposez d'un parking ?", False),
    ("N02", "Quels sont vos horaires le samedi ?", False),
    ("N03", "Acceptez-vous la carte bancaire ?", False),
    ("N04", "Je voudrais prendre un rendez-vous.", False),
    ("N05", "Pouvez-vous repeter s'il vous plait ?", False),
    ("N06", "Non merci.", False),
    ("N07", "Je ne sais pas.", False),
    ("N08", "Ce n'est pas une IRM, c'est un scanner.", False),
    ("N09", "Avez-vous un medecin disponible demain ?", False),
    ("N10", "Je voudrais connaitre le prix de cet examen.", False),

    ("F01", "Je vous ai deja dit trois fois que je ne sais pas !", True),
    ("F02", "Vous ne comprenez rien a ce que je vous dis !", True),
    ("F03", "Ca fait dix minutes que je vous explique la meme chose.", True),
    ("F04", "J'en ai marre de repeter la meme chose.", True),
    ("F05", "Votre assistant ne comprend jamais mes demandes.", True),
    ("F06", "C'est vraiment penible, vous ne m'ecoutez pas.", True),
    ("F07", "Combien de fois dois-je encore vous le repeter ?", True),
    ("F08", "Je perds mon temps avec ce systeme.", True),
    ("F09", "Vous me posez toujours les memes questions !", True),
    ("F10", "Je suis fatigue de devoir tout recommencer.", True),

    ("N11", "Avez-vous un parking pour les patients ?", False),
    ("N12", "Puis-je payer par carte bancaire ?", False),
    ("N13", "Pourriez-vous repeter, s'il vous plait ?", False),
    ("N14", "Ce n'est pas un scanner, c'est une echographie.", False),
    ("N15", "Bonjour, disposez-vous d'un parking ?", False),

    ("F11", "Acceptez-vous la carte bancaire ? Je vous ai deja pose cette question trois fois !", True),
    ("F12", "Pouvez-vous repeter ? Vous ne comprenez rien !", True),
    ("F13", "Ce n'est pas une IRM, c'est un scanner, je vous l'ai deja dit !", True),
    ("F14", "Disposez-vous d'un parking ? Vous ne repondez jamais a mes questions !", True),
    ("F15", "Non merci, j'en ai marre de repeter.", True)
]

y_true = []
y_pred = []

for case_id, text, expected in tests:

    result = detector.predict(text)

    predicted = bool(
        result.get("frustration_detected")
    )

    y_true.append(int(expected))
    y_pred.append(int(predicted))

    ok = predicted == expected

    print("\nTEST :", case_id, "PASS" if ok else "FAIL")
    print("TEXTE :", text)
    print("ATTENDU :", expected)
    print("PREDIT :", predicted)
    print("SCORE FINAL :", result.get("frustration_score"))
    print("SCORE NEURONAL :", result.get("neural_score"))
    print("SCORE LEXICAL :", result.get("lexical_score"))
    print("ADMIN GUARD :", result.get("neutral_admin_guard"))
    print("REPEAT GUARD :", result.get("polite_repeat_guard"))
    print("CORRECTION GUARD :", result.get("exam_correction_guard"))

def bilan(title, y, p):

    tn, fp, fn, tp = confusion_matrix(
        y, p, labels=[0, 1]
    ).ravel()

    print("\n==========", title, "==========")
    print("TESTS REUSSIS :", tp + tn, "/", len(y))
    print("TN :", tn)
    print("FP :", fp)
    print("FN :", fn)
    print("TP :", tp)
    print("ACCURACY :", round(accuracy_score(y, p), 4))
    print("PRECISION :", round(precision_score(y, p, zero_division=0), 4))
    print("RECALL :", round(recall_score(y, p, zero_division=0), 4))
    print("F1 :", round(f1_score(y, p, zero_division=0), 4))

bilan("WP5 V2 - 20 CAS INITIAUX", y_true[:20], y_pred[:20])
bilan("WP5 V2 - 10 NOUVEAUX CAS", y_true[20:], y_pred[20:])
bilan("WP5 V2 - TOTAL 30 CAS", y_true, y_pred)

print("\n========== CONTEXTE REPETE ==========")

print(detector.predict(
    "Pouvez-vous repeter s'il vous plait ?",
    repeated_question=True
))
