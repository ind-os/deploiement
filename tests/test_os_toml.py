import tempfile
import unittest
from pathlib import Path, PurePosixPath

from deploiement import Refus, machine, os_toml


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


class DossierServi(unittest.TestCase):
    """La copie du dossier servi d'une version, et la vérification de ses liens."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.version = Path(self.temp.name) / "version"
        self.copie = Path(self.temp.name) / "copie"
        (self.version / "public" / "css").mkdir(parents=True)
        (self.version / "public" / "index.html").write_text("<h1>Bonjour</h1>")

    def tearDown(self):
        self.temp.cleanup()

    def servir(self, chemin: str) -> None:
        machine.copier_sans_lien(self.version, chemin, self.copie)
        os_toml.verifier_le_dossier(self.copie)

    def test_un_dossier_qui_reste_dans_la_copie(self):
        (self.version / "public" / "accueil.html").symlink_to("index.html")
        self.servir("public")
        self.assertEqual((self.copie / "accueil.html").read_text(), "<h1>Bonjour</h1>")
        self.assertTrue((self.copie / "css").is_dir())

    def test_la_racine_du_depot(self):
        self.servir(".")
        self.assertTrue((self.copie / "public" / "index.html").is_file())

    def test_un_dossier_qui_manque(self):
        with self.assertRaises(Refus):
            self.servir("dist")

    def test_un_lien_qui_sort(self):
        for nom, cible in (("fuite", "/etc/passwd"), ("css/fuite", "../../../"), ("dossier", "/etc"),
                           ("voisin", "../../version")):
            lien = self.version / "public" / nom
            lien.symlink_to(cible)
            with self.assertRaises(Refus, msg=nom):
                self.servir("public")
            lien.unlink()
            machine.effacer(self.copie)

    def test_un_dossier_servi_qui_est_un_lien(self):
        (self.version / "dehors").symlink_to("/etc")
        (self.version / "dedans").symlink_to("public")
        for chemin in ("dehors", "dedans", "dehors/ssh"):
            with self.assertRaises(Refus, msg=chemin):
                self.servir(chemin)
