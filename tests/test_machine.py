import tempfile
import unittest
from pathlib import Path

from unittest import mock

from deploiement import machine
from deploiement.machine import Instance


class Machine(unittest.TestCase):
    def test_origines(self):
        self.assertEqual(machine.origines({"": "monos.exemple.ch"}), "https://monos.exemple.ch")
        self.assertEqual(machine.origines({"site": "s.exemple.ch", "backoffice": "b.exemple.ch"}),
                         "backoffice=https://b.exemple.ch,site=https://s.exemple.ch")
        self.assertEqual(machine.origines({}), "")

    def test_la_base_sans_secret(self):
        self.assertEqual(machine.url_de_la_base(Instance("monos")),
                         "postgresql://os-monos@%2Fvar%2Frun%2Fpostgresql/os-monos")
        self.assertEqual(machine.url_de_la_base(Instance("monos", "essai")),
                         "postgresql://ap-monos@%2Fvar%2Frun%2Fpostgresql/ap-monos.essai")

    def test_les_places_d_une_instance(self):
        os_, apercu = Instance("monos"), Instance("monos", "essai")
        self.assertEqual((os_.nom, os_.compte, os_.base), ("monos", "os-monos", "os-monos"))
        self.assertEqual((apercu.nom, apercu.compte, apercu.base), ("monos--essai", "ap-monos", "ap-monos.essai"))
        self.assertEqual(apercu.dossier, Path("/srv/deploiement/monos/apercus/essai"))
        self.assertEqual(apercu.reglages, Path("/etc/deploiement/monos/apercus/essai"))
        self.assertEqual((os_.secrets.name, apercu.secrets.name), ("secrets", "secrets-apercus"))
        self.assertEqual(apercu.unite, "deploiement-monos--essai.service")
        self.assertNotEqual(os_.maison, apercu.maison)

    def test_les_adresses_d_un_apercu(self):
        apercu = Instance("monos", "essai")
        with mock.patch.object(machine, "domaine_des_apercus", return_value="apercus.exemple.ch"):
            with mock.patch.object(machine, "lire_adresses", return_value={"": "monos.exemple.ch"}):
                self.assertEqual(machine.adresses(apercu), {"": "essai.apercus.exemple.ch"})
            with mock.patch.object(machine, "lire_adresses", return_value={"site": "s.ch", "backoffice": "b.ch"}):
                self.assertEqual(machine.adresses(apercu), {"site": "essai.site.apercus.exemple.ch",
                                                            "backoffice": "essai.backoffice.apercus.exemple.ch"})
            with mock.patch.object(machine, "lire_adresses", return_value={}):
                self.assertEqual(machine.adresses(apercu), {"": "essai.apercus.exemple.ch"})
        with mock.patch.object(machine, "domaine_des_apercus", return_value=None):
            self.assertEqual(machine.adresses(apercu), {})

    def test_paires(self):
        with tempfile.TemporaryDirectory() as dossier:
            fichier = Path(dossier) / "secrets"
            paires = {"SMTP_MOT_DE_PASSE": "a=b c'd\"e$f", "VIDE_DE_SENS": "x"}
            machine.ecrire_paires(fichier, paires, mode=0o640)
            self.assertEqual(machine.lire_paires(fichier), paires)
            self.assertEqual(fichier.stat().st_mode & 0o777, 0o640)
            machine.ecrire_paires(fichier, {"": "monos.exemple.ch"})
            self.assertEqual(machine.lire_paires(fichier), {"": "monos.exemple.ch"})
