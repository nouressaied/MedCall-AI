
import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import Mock
from src.agent import wp7


class Tests(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = wp7.AUDIT
        wp7.AUDIT = Path(self.tmp.name) / "audit.jsonl"

        self.s = {
            "cancellation": {
                "step": "CONFIRM",
                "name": "FAKE SECRET"
            }
        }

        self.core = Mock(return_value="Réponse métier")

        self.pred = Mock(return_value={
            "frustration_detected": False,
            "frustration_score": 0.1
        })

        self.sec = Mock(return_value={
            "status": "CONTINUE"
        })

    def tearDown(self):
        wp7.AUDIT = self.old
        self.tmp.cleanup()

    def turn(self, t):
        return wp7.turn(
            t, self.s, self.core, self.pred, self.sec
        )

    def phase(self):
        return wp7.state(self.s)["phase"]

    # 1. Demande explicite de transfert humain
    def test_human(self):
        self.turn("Je veux parler à une secrétaire")

        self.assertEqual(self.phase(), "TRANSFERRED")
        self.assertIsNone(self.s["cancellation"])

        self.turn("Oui je confirme")
        self.core.assert_not_called()

    # 2. Demande médicale hors périmètre
    def test_medical(self):
        self.sec.return_value = {"status": "ESCALATE"}

        self.turn("Est-ce que mes symptômes sont graves ?")

        self.assertEqual(self.phase(), "TRANSFERRED")
        self.core.assert_not_called()

    # 3. Frustration : acceptation du transfert
    def test_frustration_accept(self):
        self.pred.return_value = {
            "frustration_detected": True,
            "frustration_score": 0.85
        }

        self.turn("Vous répétez toujours la même chose")
        self.assertEqual(self.phase(), "OFFERED")

        self.turn("Oui")
        self.assertEqual(self.phase(), "TRANSFERRED")

        self.core.assert_not_called()

    # 4. Frustration : refus du transfert
    def test_frustration_decline(self):
        self.pred.return_value = {
            "frustration_detected": True,
            "frustration_score": 0.85
        }

        self.turn("Vous répétez toujours la même chose")
        self.assertEqual(self.phase(), "OFFERED")

        self.turn("Non merci")
        self.assertEqual(self.phase(), "ACTIVE")

        self.core.assert_not_called()

    # 5. Confirmation neutre
    def test_neutral_confirmation(self):
        self.turn("Oui")
        self.core.assert_called_once()

    # 6. Refus neutre
    def test_neutral_refusal(self):
        self.turn("Aucun de ces horaires ne me convient.")
        self.core.assert_called_once()

    # 7. Échecs audio répétés
    # Correctif : proposition de transfert,
    # et non transfert automatique.
    def test_audio(self):
        wp7.audio_failure(self.s)
        self.assertEqual(self.phase(), "ACTIVE")

        wp7.audio_failure(self.s)
        self.assertEqual(self.phase(), "OFFERED")

        self.core.assert_not_called()

    # 8. Échec audio : acceptation du transfert
    def test_audio_transfer_accept(self):
        wp7.audio_failure(self.s)
        wp7.audio_failure(self.s)

        self.assertEqual(self.phase(), "OFFERED")

        self.turn("Oui")

        self.assertEqual(self.phase(), "TRANSFERRED")
        self.core.assert_not_called()

    # 9. Échec audio : refus du transfert
    def test_audio_transfer_decline(self):
        wp7.audio_failure(self.s)
        wp7.audio_failure(self.s)

        self.assertEqual(self.phase(), "OFFERED")

        self.turn("Non merci")

        self.assertEqual(self.phase(), "ACTIVE")
        self.core.assert_not_called()

    # 10. Ambiguïté persistante
    def test_ambiguity(self):

        def fn(t, s):
            s["_wp7_status"] = "AMBIGUOUS_EXAM"
            return "Précisez."

        self.core.side_effect = fn

        self.turn("Examen")
        self.turn("Je ne sais pas")

        self.assertEqual(self.phase(), "ACTIVE")

        self.turn("Toujours pas")

        self.assertEqual(self.phase(), "TRANSFERRED")

    # 11. Demande hors périmètre
    def test_route(self):

        def fn(t, s):
            s["_wp7_route"] = "HUMAN_TRANSFER"
            return "Assistance."

        self.core.side_effect = fn

        self.turn("Commander une pizza")

        self.assertEqual(self.phase(), "TRANSFERRED")

    # 12. Confidentialité des journaux
    def test_privacy(self):
        self.turn("FAKE SECRET 12345678")

        data = wp7.AUDIT.read_text(encoding="utf8")

        self.assertNotIn("FAKE SECRET", data)
        self.assertNotIn("12345678", data)
        self.assertEqual(
            json.loads(data)["event"],
            "CONTINUE"
        )

    # 13. Erreur technique
    def test_technical(self):
        self.core.side_effect = RuntimeError("FAKE SECRET")

        self.turn("Bonjour")

        self.assertEqual(self.phase(), "TRANSFERRED")

        self.assertNotIn(
            "FAKE SECRET",
            wp7.AUDIT.read_text(encoding="utf8")
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
