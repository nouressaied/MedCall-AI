"""Tests unitaires WP4 de faisabilité : mocks uniquement, aucune DB ouverte.
Exécution : python -m scripts.test_wp4_faisabilite
"""
import unittest
from unittest.mock import MagicMock, patch
from src.exams import exam_service as s

EXAM = {'exam_id':'EX001','nom_examen':'IRM du genou droit'}
ENTITES = {'modality':'IRM','anatomy':'genou','laterality':'droit'}

class FaisabiliteWP4(unittest.TestCase):
    def setUp(self):
        self.patches = [patch.object(s, x) for x in (
            'rechercher_examen_par_entites', 'get_connection','examen_configure',
            'verifier_disponibilite','rechercher_creneaux','rechercher_creneaux_par_date')]
        (self.matcher,self.connection,self.config,self.verify,self.search,self.search_date) = [p.start() for p in self.patches]
        self.addCleanup(lambda: [p.stop() for p in reversed(self.patches)])
        self.matcher.return_value = {'status':'PENDING_CONFIRMATION','exam':EXAM}
        self.connection.return_value.__enter__.return_value = MagicMock(name='mock_connection')
        self.config.return_value = True
        self.search.return_value = []
        self.search_date.return_value = []
    def test_01_ambigu_nouvre_pas_sqlite(self):
        self.matcher.return_value={'status':'NEED_CLARIFICATION','reason':'MULTIPLE_MATCHES','candidates':[]}
        r=s.consulter_examen(ENTITES)
        self.assertEqual(r['status'],'NEED_CLARIFICATION')
        self.connection.assert_not_called()
    def test_02_non_configure(self):
        self.config.return_value=False
        r=s.consulter_examen(ENTITES)
        self.assertEqual(r['status'],'NOT_BOOKABLE')
        self.assertFalse(r['available'])
        self.search.assert_not_called()
    def test_03_aucun_creneau(self):
        r=s.consulter_examen(ENTITES)
        self.assertEqual(r['status'],'NO_SLOTS')
        self.assertFalse(r['available'])
    def test_04_creneaux_disponibles(self):
        self.search.return_value=[{'slot_date':'2026-11-23','slot_time':'14:00','slot_id':1}]
        r=s.consulter_examen(ENTITES,limite=2)
        self.assertEqual(r['status'],'SLOTS_FOUND')
        self.assertEqual(r['slots'][0]['slot_id'],1)
        self.search.assert_called_once_with('EX001',limite=2)
    def test_05_recherche_date_precise(self):
        self.search_date.return_value=[{'slot_date':'2026-11-23','slot_time':'14:00'}]
        r=s.consulter_examen(ENTITES,date='2026-11-23',limite=3)
        self.assertEqual(r['status'],'SLOTS_FOUND')
        self.search_date.assert_called_once_with('EX001','2026-11-23',limite=3)
    def test_06_verification_date_heure(self):
        self.verify.return_value={'status':'AVAILABLE','available':True,'slot':{'slot_id':5}}
        r=s.consulter_examen(ENTITES,date='2026-11-23',heure='14:00')
        self.assertTrue(r['available'])
        self.assertEqual(r['slot']['slot_id'],5)
        self.verify.assert_called_once_with('EX001','2026-11-23','14:00')
    def test_07_indisponibilite_horaire(self):
        self.verify.return_value={'status':'UNAVAILABLE','available':False,'message':'Non disponible'}
        r=s.consulter_examen(ENTITES,date='2026-11-23',heure='14:00')
        self.assertFalse(r['available'])
        self.assertEqual(r['status'],'UNAVAILABLE')
    def test_08_heure_seule_ne_declenche_pas_verification(self):
        r=s.consulter_examen(ENTITES,heure='14:00')
        self.assertEqual(r['status'],'NO_SLOTS')
        self.verify.assert_not_called()

if __name__=='__main__':
    unittest.main(verbosity=2)
