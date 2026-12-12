import tempfile
import unittest
from pathlib import Path

from deploiement import machine


class Machine(unittest.TestCase):
    def test_origines(self):
        self.assertEqual(machine.origines({"": "monos.exemple.ch"}), "https://monos.exemple.ch")
        self.assertEqual(machine.origines({"site": "s.exemple.ch", "backoffice": "b.exemple.ch"}),
                         "backoffice=https://b.exemple.ch,site=https://s.exemple.ch")
        self.assertEqual(machine.origines({}), "")

    def test_la_base_sans_secret(self):
        self.assertEqual(machine.url_de_la_base("monos"), "postgresql://os-monos@%2Fvar%2Frun%2Fpostgresql/os-monos")

    def test_paires(self):
        with tempfile.TemporaryDirectory() as dossier:
            fichier = Path(dossier) / "secrets"
            paires = {"SMTP_MOT_DE_PASSE": "a=b c'd\"e$f", "VIDE_DE_SENS": "x"}
            machine.ecrire_paires(fichier, paires, mode=0o640)
            self.assertEqual(machine.lire_paires(fichier), paires)
            self.assertEqual(fichier.stat().st_mode & 0o777, 0o640)
            machine.ecrire_paires(fichier, {"": "monos.exemple.ch"})
            self.assertEqual(machine.lire_paires(fichier), {"": "monos.exemple.ch"})
