import unittest, statistics, time, json
from src.qualification.wp2_wp3_candidate import targeted_intent, adapt_v3, resolve_candidate
CASES = [('Puis-je venir récupérer un compte rendu sans rendez-vous ?', 'GENERAL_INFO'), ('Quand puis-je retirer mes résultats au secrétariat ?', 'GENERAL_INFO'), ('Combien de temps dure la radio du bassin en général ?', 'EXAM_INFO'), ('Quelle est la durée de l’IRM du genou ?', 'EXAM_INFO'), ('Pouvez-vous programmer une IRM de mon épaule gauche ?', 'BOOK_APPOINTMENT'), ('Pourriez-vous programmer un scanner thoracique ?', 'BOOK_APPOINTMENT'), ('Puis-je récupérer mon compte rendu et annuler mon rendez-vous ?', None), ('Pouvez-vous interpréter mes résultats ?', None), ('Combien de temps dure l’attente avant une IRM ?', None), ('Combien de temps dure la radio et puis-je réserver ?', None), ('Pouvez-vous programmer une IRM mais pas maintenant ?', None), ('Pouvez-vous programmer le logiciel du scanner ?', None), ('Je ne veux pas programmer une IRM.', None), ('Pouvez-vous programmer une IRM sans injection ?', None), ('Puis-je récupérer mes résultats pour un diagnostic ?', None), ('Combien de temps dure la radio avant mon rendez-vous ?', None)]
class Checks(unittest.TestCase):
    def test_intents(self):
        for text, expected in CASES:
            with self.subTest(text=text):
                got=targeted_intent(text)
                self.assertEqual(got[0] if got else None,expected)
    def test_preserve_existing_rule(self):
        r={'intent':'CHECK_AVAILABILITY','decision':'CONTEXT_RULE','rule':'EXISTING'}
        self.assertIs(resolve_candidate(CASES[0][0],r),r)
    def test_uncertain_fallback(self):
        r={'intent':'EXAM_INFO','decision':'XLM_ROBERTA','clarification_recommandee':True}
        self.assertIs(resolve_candidate('Une question ambiguë',r),r)
    def test_candidate_resolution(self):
        r={'intent':'BOOK_APPOINTMENT','decision':'XLM_ROBERTA','score':.54,'clarification_recommandee':True}
        z=resolve_candidate(CASES[0][0],r)
        self.assertEqual(z['intent'],'GENERAL_INFO'); self.assertEqual(z['score'],.54)
        self.assertFalse(z['clarification_recommandee'])
    def test_pool_radio(self):
        self.assertEqual(adapt_v3(CASES[2][0],'How long does the pool radio last in general?')[0],'How long does the pelvic X-ray last in general?')
    def test_nonmedical(self):
        self.assertEqual(adapt_v3('Le scanner de documents est cassé.','The document scanner is broken.')[0],'The document scanner is broken.')
    def test_time(self):
        s='At 4:00, but not at 4:00 in the morning.'
        self.assertEqual(adapt_v3('À 16 heures, mais pas à 4 heures du matin.',s)[0],s)
    def test_negation(self):
        self.assertEqual(adapt_v3('Je ne veux pas de radio du bassin.',"I don't want a pool radio.")[0],"I don't want a pelvic X-ray.")
if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Checks)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful(): raise SystemExit(1)
    durations=[]
    r={'intent':'EXAM_INFO','decision':'XLM_ROBERTA','clarification_recommandee':False}
    for _ in range(200):
        for fr,_ in CASES:
            start=time.perf_counter(); adapt_v3(fr,'How long does the pool radio last in general?'); resolve_candidate(fr,r); durations.append((time.perf_counter()-start)*1000)
    print(json.dumps({'iterations':len(durations),'mean_ms':statistics.mean(durations),'p95_ms':sorted(durations)[int(.95*len(durations))-1],'scope':'pure rules only, synthetic inputs; not E2E'},indent=2))
