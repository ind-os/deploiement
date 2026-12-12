import unittest

from deploiement import Refus, noms


class Noms(unittest.TestCase):
    def test_nom_os(self):
        for bon in ("page", "medados", "atelier-prod", "a1"):
            self.assertEqual(noms.nom_os(bon), bon)
        for mauvais in ("", "Page", "-page", "page-", "pa--ge", "pa_ge", "../page", "a" * 29, ".ssh", "page;ls"):
            with self.assertRaises(Refus, msg=mauvais):
                noms.nom_os(mauvais)

    def test_les_gestes_de_la_machine_ne_nomment_pas_un_os(self):
        for nom in ("aide", "cle"):
            with self.assertRaises(Refus):
                noms.nom_os(nom)

    def test_slug(self):
        self.assertEqual(noms.slug("claude/ajout-agenda"), "claude-ajout-agenda")
        self.assertEqual(noms.slug("Fix_Page"), "fix-page")
        self.assertEqual(noms.slug("essai"), "essai")
        for mauvais in ("---", "a..b", "-a", "a b", "a.lock", "é"):
            with self.assertRaises(Refus, msg=mauvais):
                noms.slug(mauvais)

    def test_domaine(self):
        for bon in ("page.proto.exemple.ch", "exemple.ch", "a-b.c1.ch"):
            self.assertEqual(noms.domaine(bon), bon)
        for mauvais in ("exemple", "Exemple.ch", "-a.ch", "a..ch", "a.ch.", "a b.ch", "a.ch{", "*.exemple.ch"):
            with self.assertRaises(Refus, msg=mauvais):
                noms.domaine(mauvais)

    def test_adresse(self):
        self.assertEqual(noms.adresse("monos.exemple.ch"), ("", "monos.exemple.ch"))
        self.assertEqual(noms.adresse("site=site.exemple.ch"), ("site", "site.exemple.ch"))
        for mauvais in ("=exemple.ch", "Site=exemple.ch", "site=", "a=b=exemple.ch"):
            with self.assertRaises(Refus, msg=mauvais):
                noms.adresse(mauvais)

    def test_commit(self):
        self.assertEqual(noms.commit("a" * 40), "a" * 40)
        for mauvais in ("a" * 39, "A" * 40, "main", "a" * 40 + "\n"):
            with self.assertRaises(Refus, msg=mauvais):
                noms.commit(mauvais)

    def test_secret(self):
        self.assertEqual(noms.secret("SMTP_HOTE"), "SMTP_HOTE")
        for mauvais in ("smtp", "1A", "A-B", "PORT", "DATABASE_URL", "ADDRESSES", "PATH", "MISE_ENV", "A" * 65):
            with self.assertRaises(Refus, msg=mauvais):
                noms.secret(mauvais)

    def test_cle_publique(self):
        cle = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOk manu@mac"
        self.assertEqual(noms.cle_publique(cle + "\n"), cle)
        for mauvais in ("AAAA manu", 'command="sh" ssh-ed25519 AAAA', "ssh-ed25519 AAAA\nssh-ed25519 BBBB",
                        'ssh-ed25519 AAAA a"b'):
            with self.assertRaises(Refus, msg=mauvais):
                noms.cle_publique(mauvais)

    def test_depot_s3(self):
        self.assertEqual(noms.depot_s3("s3:https://s3.exemple.ch/sauvegardes/page"), "s3:https://s3.exemple.ch/sauvegardes/page")
        for texte in ("s3:http://s3.exemple.ch/b", "s3:https://s3.exemple.ch/", "sftp:moi@nas:/b", "s3:https://h/b/../c x"):
            with self.assertRaises(Refus, msg=texte):
                noms.depot_s3(texte)

    def test_url(self):
        noms.url("https://hc-ping.com/0f3c-11aa")
        for texte in ("http://hc-ping.com/x", "https://hc-ping.com/x y", "https://hc-ping.com/x?y=1"):
            with self.assertRaises(Refus, msg=texte):
                noms.url(texte)

    def test_instantane(self):
        noms.instantane("latest")
        noms.instantane("4a1b2c3d")
        with self.assertRaises(Refus):
            noms.instantane("--target=/")

    def test_apercu(self):
        self.assertEqual(noms.apercu("claude-ajout-agenda"), "claude-ajout-agenda")
        for texte in ("-", "../x", "Essai", "a--b", "", "a" * 64):
            with self.assertRaises(Refus, msg=texte):
                noms.apercu(texte)
