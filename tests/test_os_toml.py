import tempfile
import unittest
from pathlib import Path, PurePosixPath

from deploiement import Refus, os_toml


class Lire(unittest.TestCase):
    def test_servir(self):
        self.assertEqual(os_toml.servir(os_toml.lire('servir = "."')), PurePosixPath("."))
        self.assertEqual(os_toml.servir(os_toml.lire('servir = "public"')), PurePosixPath("public"))

    def test_refus(self):
        for texte in ("", 'servir = "."\nlancer = "x"', 'servir = "."\ncouleur = "bleu"', 'lancer = "x"',
                      'servir = "."\nconstruire = "x"', "servir = ", "servir = 3"):
            with self.assertRaises(Refus, msg=texte):
                os_toml.servir(os_toml.lire(texte))

    def test_un_dossier_du_depot(self):
        for dossier in ("/etc", "../x", "a/../../x", ""):
            with self.assertRaises(Refus, msg=dossier):
                os_toml.servir({"servir": dossier})


class VerifierLeDossier(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.version = Path(self.temp.name) / "version"
        (self.version / "public" / "css").mkdir(parents=True)
        (self.version / "public" / "index.html").write_text("<h1>Bonjour</h1>")

    def tearDown(self):
        self.temp.cleanup()

    def test_un_dossier_qui_reste_dans_la_version(self):
        (self.version / "public" / "accueil.html").symlink_to("index.html")
        self.assertEqual(os_toml.verifier_le_dossier(self.version, PurePosixPath("public")),
                         (self.version / "public").resolve())

    def test_un_dossier_qui_manque(self):
        with self.assertRaises(Refus):
            os_toml.verifier_le_dossier(self.version, PurePosixPath("dist"))

    def test_un_lien_qui_sort(self):
        for nom, cible in (("fuite", "/etc/passwd"), ("css/fuite", "../../../"), ("dossier", "/etc")):
            lien = self.version / "public" / nom
            lien.symlink_to(cible)
            with self.assertRaises(Refus, msg=nom):
                os_toml.verifier_le_dossier(self.version, PurePosixPath("public"))
            lien.unlink()

    def test_un_dossier_servi_qui_est_un_lien_qui_sort(self):
        (self.version / "dehors").symlink_to("/etc")
        with self.assertRaises(Refus):
            os_toml.verifier_le_dossier(self.version, PurePosixPath("dehors"))
