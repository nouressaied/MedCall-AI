import unittest
from unittest.mock import Mock, patch
from src.agent import wp7
from src.qualification.security_filter import filtrer_demande

class Tests(unittest.TestCase):
    def setUp(self):
        self.s={}
        self.core=Mock(return_value="Précisez.")
        self.pred=Mock(return_value={"frustration_detected":False,"frustration_score":0.1})
        self.addCleanup(patch.stopall)
        patch.object(wp7,"log").start()
    def turn(self,t):
        return wp7.turn(t,self.s,self.core,self.pred,filtrer_demande)
    def test_medical(self):
        for t in ("Est-ce que mes symptômes sont graves ?", "Mes douleurs sont graves ?", "Que signifient mes résultats ?", "Quel examen dois-je faire ?"):
            with self.subTest(t=t):
                self.s={}
                self.assertEqual(filtrer_demande(t)["reason"],"MEDICAL_ADVICE")
                self.turn(t)
                self.assertEqual(wp7.state(self.s)["phase"],"TRANSFERRED")
        self.core.assert_not_called()
    def test_emergency_priority(self):
        self.turn("Je ne peux plus respirer, je veux parler à un humain.")
        self.assertEqual(wp7.log.call_args.args[2],"POTENTIAL_EMERGENCY")
        self.core.assert_not_called()
    def test_admin(self):
        for t in ("Quels sont les horaires du centre ?", "Comment se déroule une IRM ?", "Je voudrais réserver une IRM du genou gauche."):
            self.assertEqual(filtrer_demande(t)["status"],"CONTINUE")
            self.turn(t)
        self.assertEqual(self.core.call_count,3)
    def test_ambiguity(self):
        def ambiguous(t,s):
            s["_wp7_status"]="NEED_CLARIFICATION"
            return "Précisez."
        self.core.side_effect=ambiguous
        for t in ("Je voudrais une IRM", "Je ne sais pas", "Toujours pas"):
            self.turn(t)
            if t!="Toujours pas":
                self.assertEqual(wp7.state(self.s)["phase"],"ACTIVE")
        self.assertEqual(wp7.state(self.s)["phase"],"TRANSFERRED")
    def test_frustration(self):
        self.pred.return_value={"frustration_detected":True,"frustration_score":0.8}
        self.turn("Arrêtez de répéter !")
        self.assertEqual(wp7.state(self.s)["phase"],"OFFERED")
        self.turn("Oui")
        self.assertEqual(wp7.state(self.s)["phase"],"TRANSFERRED")
        self.core.assert_not_called()

    def test_audio(self):
        wp7.audio_failure(self.s)
        self.assertEqual(
            wp7.state(self.s)["phase"], "ACTIVE"
        )

        wp7.audio_failure(self.s)
        self.assertEqual(
            wp7.state(self.s)["phase"], "OFFERED"
        )

if __name__=="__main__":
    unittest.main(verbosity=2)
