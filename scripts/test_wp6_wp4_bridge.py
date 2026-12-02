"""Tests isolés du raccordement WP4/WP6, sans Ollama ni SQLite."""
from src.agent.booking_wp4_bridge import repondre_avec_secours_wp4

class Dialogue:
    def __init__(self): self.reçus=[]
    def repondre(self, texte):
        self.reçus.append(texte)
        return {"status": "EXAM_TO_CONFIRM" if "IRM du genou gauche" in texte else "NEED_CLARIFICATION", "answer": texte}

def verif(nom, texte, r, attendu, llm):
    d=Dialogue(); appels=[]
    def resolver(q, utiliser_ollama):
        assert utiliser_ollama
        appels.append(q)
        return r
    resultat,n=repondre_avec_secours_wp4(d,texte,resolver)
    assert d.reçus==[attendu], (nom,d.reçus)
    assert n==llm and len(appels)==(1 if 'irn' in texte.lower() or 'échographi' in texte.lower() else 0)
    print('OK',nom,'->',resultat['status'],'| appels WP4:',n)

verif('IRN avec côté', 'Je voudrais réserver une IRN du genou gauche.',
      {'entities':{'modality':'IRM','anatomy':'genou','laterality':'gauche'},'source':'RULES_AND_OLLAMA','llm_called':True},
      'Je voudrais réserver une IRM du genou gauche.',1)
verif('IRN sans côté', 'Je veux une IRN du genou.',
      {'entities':{'modality':'IRM','anatomy':'genou','laterality':None},'source':'RULES_AND_OLLAMA','llm_called':True},
      'Je veux une IRM du genou.',1)
verif('LLM échoué', 'Je veux une IRN du genou gauche.',
      {'entities':{},'source':'RULES','llm_called':True},
      'Je veux une IRN du genou gauche.',1)
verif('pas de conversion inventée', 'Je veux une IRN du genou gauche.',
      {'entities':{'modality':'Scanner'},'source':'RULES_AND_OLLAMA','llm_called':True},
      'Je veux une IRN du genou gauche.',1)
verif('termes exacts', 'Je voudrais réserver une IRM du genou gauche.', {},
      'Je voudrais réserver une IRM du genou gauche.',0)
verif('date conservée', 'Je voudrais une IRN du genou gauche le 27 novembre à 14 heures.',
      {'entities':{'modality':'IRM'},'source':'RULES_AND_OLLAMA','llm_called':True},
      'Je voudrais une IRM du genou gauche le 27 novembre à 14 heures.',1)
verif('écho mal transcrite', 'Je voudrais une échographi abdominale.',
      {'entities':{'modality':'Échographie'},'source':'RULES_AND_OLLAMA','llm_called':True},
      'Je voudrais une échographie abdominale.',1)
print('BILAN 7/7 : aucun appel réseau ni écriture SQLite')
