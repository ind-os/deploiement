import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from deploiement import Refus, machine


class Verrou(unittest.TestCase):
    """Le verrou d'un OS, sur un dossier de réglages provisoire à la place de /etc/deploiement."""

    def setUp(self):
        self.reglages = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(machine, "REGLAGES", self.reglages))
        (self.reglages / "monos").mkdir()

    def test_un_os_qui_n_existe_pas_se_refuse(self):
        with self.assertRaisesRegex(Refus, "n'existe pas"):
            with machine.verrou("autre"):
                self.fail("Le geste ne se joue pas.")

    def test_un_geste_qui_attend_un_retirer_s_arrete(self):
        """Le geste attend le verrou que tient un retirer ; l'OS effacé, il se refuse et ne recrée rien."""
        pris, issue = threading.Event(), {}

        def attendre():
            pris.wait()
            try:
                with machine.verrou("monos"):
                    issue["joue"] = True
            except Refus as refus:
                issue["refus"] = str(refus)

        geste = threading.Thread(target=attendre)
        geste.start()
        with machine.verrou("monos"):
            pris.set()
            geste.join(timeout=0.2)
            self.assertTrue(geste.is_alive(), "Le geste attend le verrou.")
            shutil.rmtree(self.reglages / "monos")
        geste.join(timeout=5)
        self.assertNotIn("joue", issue)
        self.assertIn("n'existe pas", issue.get("refus", ""))
        self.assertFalse((self.reglages / "monos").exists())
