import unittest

from deploiement import Refus
from deploiement.demande import Demande, lire


class Lire(unittest.TestCase):
    def test_aide(self):
        self.assertEqual(lire(""), Demande("aide"))
        self.assertEqual(lire("aide"), Demande("aide"))

    def test_push(self):
        for chemin in ("'page'", "'/page'", "'page.git'", "'/page.git/'"):
            self.assertEqual(lire(f"git-receive-pack {chemin}"), Demande("pousser", "page"), chemin)

    def test_geste(self):
        self.assertEqual(lire("page creer"), Demande("creer", "page"))
        self.assertEqual(lire("page adresse poser site=site.exemple.ch"),
                         Demande("adresse", "page", ["poser", "site=site.exemple.ch"]))

    def test_cle(self):
        self.assertEqual(lire("cle lister"), Demande("cle", None, ["lister"]))
        self.assertEqual(lire("page cle autoriser livrer ssh-ed25519 AAAA robot"),
                         Demande("cle", "page", ["autoriser", "livrer", "ssh-ed25519", "AAAA", "robot"]))

    def test_gestes_de_la_machine(self):
        self.assertEqual(lire("etat"), Demande("etat"))
        self.assertEqual(lire("surveillance poser"), Demande("surveillance", None, ["poser"]))
        self.assertEqual(lire("page etat"), Demande("etat", "page"))

    def test_refus(self):
        for commande in ("git-upload-pack 'page'", "git-receive-pack '../etc'", "page", "Page creer", "'page"):
            with self.assertRaises(Refus, msg=commande):
                lire(commande)
