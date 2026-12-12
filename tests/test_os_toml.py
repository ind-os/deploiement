import tempfile
import unittest
from pathlib import Path, PurePosixPath

from deploiement import Refus, os_toml


COMPLET = """
construire = "make"
avant      = "./migrer"
lancer     = "./serveur"
demo       = "./remplir"
dev        = "./serveur --a-chaud"
base       = "postgres"
donnees    = "stockage"
adresses   = ["backoffice", "site"]
"""


class Lire(unittest.TestCase):
    def test_servir(self):
        self.assertEqual(os_toml.lire('servir = "."')["servir"], PurePosixPath("."))
        self.assertEqual(os_toml.lire('servir = "public"')["servir"], PurePosixPath("public"))

    def test_toutes_les_cles(self):
        regles = os_toml.lire(COMPLET)
        self.assertEqual(regles["lancer"], "./serveur")
        self.assertEqual(regles["donnees"], PurePosixPath("stockage"))
        self.assertEqual(regles["adresses"], ["backoffice", "site"])

    def test_refus(self):
        for texte in ("", 'servir = "."\nlancer = "x"', 'servir = "."\ncouleur = "bleu"', "servir = ",
                      "servir = 3", 'lancer = ""', "lancer = 3", 'lancer = "x"\nbase = "mysql"',
                      'lancer = "x"\ndonnees = "."', 'lancer = "x"\nadresses = "site"',
                      'lancer = "x"\nadresses = ["site", "site"]', 'lancer = "x"\nadresses = ["Site"]'):
            with self.assertRaises(Refus, msg=texte):
                os_toml.lire(texte)

    def test_un_dossier_du_depot(self):
        for dossier in ("/etc", "../x", "a/../../x", ""):
            for cle in ("servir", "donnees"):
                with self.assertRaises(Refus, msg=dossier):
                    os_toml.lire(f'lancer = "x"\n{cle} = "{dossier}"' if cle == "donnees" else f'servir = "{dossier}"')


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
