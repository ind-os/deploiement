import unittest
from pathlib import Path

from deploiement.caddy import configuration


class Configuration(unittest.TestCase):
    def test_chaque_adresse_sert_le_dossier(self):
        texte = configuration("page", {"site": "site.exemple.ch", "admin": "admin.exemple.ch"},
                              Path("/srv/deploiement/page/servi"))
        self.assertIn("admin.exemple.ch {\n\troot * /srv/deploiement/page/servi\n\tfile_server\n", texte)
        self.assertLess(texte.index("admin.exemple.ch"), texte.index("site.exemple.ch"))

    def test_sans_adresse(self):
        self.assertNotIn("{", configuration("page", {}, Path("/srv/deploiement/page/servi")))
