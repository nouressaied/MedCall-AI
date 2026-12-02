"""Démo interactive et reproductible du WP5 (lexical avant entraînement)."""
from src.frustration import WP5Detector


def main():
    detector = WP5Detector()
    examples = [
        "Je voudrais réserver une IRM du genou.",
        "Je ne sais pas quelle région examiner.",
        "Je vous ai déjà dit trois fois que je ne sais pas !",
        "Je suis inquiet pour mes résultats médicaux.",
        "Arrêtez de répéter la même question !",
        "Aucun de ces horaires ne me convient.",
    ]
    for text in examples:
        result=detector.predict(text)
        print(text)
        print(f"  {result['label']} score={result['frustration_score']:.3f} "
              f"seuil={result['threshold']:.3f} source={result['source']}")

if __name__=="__main__":main()
