"""WP4 : verifie la traçabilite de la methode de matching (lecture seule)."""
from src.exams.entity_extractor import extraire_entites
from src.exams.matcher import rechercher_examen_par_entites

cas = [
    ("IRM du genou droit", "EX001", "EXACT_NAME"),
    ("Je veux une IRM du genou droit", "EX001", "EXPLICIT_NAME"),
    ("Radiographie du genou droit en charge", "EX184", "EXACT_NAME"),
    ("Je voudrais une radio du genou droit", None, "AMBIGUOUS_CANDIDATES"),
    ("Je voudrais un Coroscanner", "EX141", "EXPLICIT_NAME"),
]
for phrase, attendu, methode in cas:
    e = extraire_entites(phrase)
    r = rechercher_examen_par_entites(e, question=phrase)
    obtenu = (r.get("exam") or {}).get("exam_id")
    if attendu is None:
        assert r["status"] == "NEED_CLARIFICATION", (phrase, r)
        assert r["confidence_level"] == "AMBIGUOUS", (phrase, r)
    else:
        assert obtenu == attendu, (phrase, r)
        assert r["match_method"] == methode, (phrase, r)
        assert r["confidence_calibrated"] is False, (phrase, r)
        assert r["requires_confirmation"] is True, (phrase, r)
    print("OK", phrase, "=>", r["status"], obtenu, r["match_method"])
print("5/5 tests de traçabilite de confiance OK")
