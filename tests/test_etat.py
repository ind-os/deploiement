import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploiement import etat
from deploiement.machine import Instance

EN_SERVICE = "a" * 40


class EtatDUneInstance(unittest.TestCase):
    """Ce dont souffre un OS, avec des doublures à la place du système : une adresse qui répond 502 par Caddy."""

    def setUp(self):
        self.reglages = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.dossiers = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(etat.machine, "REGLAGES", self.reglages))
        self.enterContext(mock.patch.object(etat.machine, "DOSSIERS", self.dossiers))
        self.en_service = self.enterContext(mock.patch.object(etat.mise_en_service, "en_service"))
        self.enterContext(mock.patch.object(etat.service, "actif", return_value=True))
        self.enterContext(mock.patch.object(etat.machine, "adresses", return_value={"": "monos.exemple.ch"}))
        self.enterContext(mock.patch.object(etat, "verifier_l_adresse", return_value=("502", False)))

    def test_un_os_sans_version_se_dit_sans_alerter(self):
        self.en_service.return_value = None
        lignes, souffre = etat.etat_d_une_instance(Instance("monos"), set())
        self.assertIn("sans version", lignes[0])
        self.assertIn("https://monos.exemple.ch/  502", lignes[1])
        self.assertEqual(souffre, [])

    def test_un_os_en_service_qui_ne_repond_pas_alerte(self):
        self.en_service.return_value = EN_SERVICE
        lignes, souffre = etat.etat_d_une_instance(Instance("monos"), set())
        self.assertIn("tourne", lignes[0])
        self.assertEqual(souffre, ["monos.exemple.ch 502"])


class EtatDeLaMachine(unittest.TestCase):
    """La machine, ses fichiers du système remplacés par des fichiers provisoires."""

    def setUp(self):
        dossier = Path(self.enterContext(tempfile.TemporaryDirectory()))
        memoire = dossier / "meminfo"
        memoire.write_text("MemTotal:  8000000 kB\nMemAvailable:  4000000 kB\n")
        self.redemarrage = dossier / "reboot-required"
        self.enterContext(mock.patch.object(etat, "MEMOIRE", memoire))
        self.enterContext(mock.patch.object(etat, "REDEMARRAGE", self.redemarrage))
        self.enterContext(mock.patch.object(etat, "SURVEILLANCE", dossier / "surveillance"))
        self.enterContext(mock.patch.object(etat.shutil, "disk_usage", return_value=mock.Mock(used=1, total=10)))

    def test_sans_redemarrage_attendu_rien_ne_se_dit(self):
        lignes, souffre = etat.etat_de_la_machine()
        self.assertFalse(any("redémarrage" in ligne for ligne in lignes))
        self.assertEqual(souffre, [])

    def test_un_redemarrage_attendu_se_dit_sans_alerter(self):
        self.redemarrage.write_text("*** System restart required ***\n")
        self.redemarrage.with_suffix(".pkgs").write_text("linux-image-6.8.0-90-generic\nlinux-base\nlinux-base\n")
        lignes, souffre = etat.etat_de_la_machine()
        self.assertIn("redémarrage attendu par une mise à jour : linux-base, linux-image-6.8.0-90-generic", lignes[-1])
        self.assertEqual(souffre, [])
