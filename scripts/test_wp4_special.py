from src.exams.entity_extractor import extraire_entites
from src.exams.matcher import rechercher_examen_par_entites
for phrase,expected in [
    ("Coroscanner", "EX141"),
    ("Je souhaite faire un coroscanner", "EX141"),
    ("Uroscanner", "EX144"),
    ("Je voudrais un uroscanner", "EX144"),
    ("scanner coronaire", "EX141"),
    ("scanner urinaire", "EX144"),
]:
    ent = extraire_entites(phrase)
    res = rechercher_examen_par_entites(ent, question=phrase)
    actual = (res.get("exam") or {}).get("exam_id")
    print(phrase, actual, res["status"])
    assert actual == expected, (phrase,actual,expected)
