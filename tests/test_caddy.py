import unittest
from pathlib import Path

from deploiement.caddy import configuration


class Configuration(unittest.TestCase):
    def test_un_dossier_servi(self):
        texte = configuration("page", {"site": "site.exemple.ch", "admin": "admin.exemple.ch"},
                              Path("/srv/deploiement/page/servi"), 5001)
        self.assertIn("admin.exemple.ch {\n\troot * /srv/deploiement/page/servi\n\tfile_server\n", texte)
        self.assertLess(texte.index("admin.exemple.ch"), texte.index("site.exemple.ch"))

    def test_un_os_qui_se_lance(self):
        texte = configuration("monos", {"": "monos.exemple.ch"}, None, 5002)
        self.assertIn("monos.exemple.ch {\n\treverse_proxy 127.0.0.1:5002\n}", texte)

    def test_un_apercu_a_chaud(self):
        texte = configuration("monos--essai", {"": "essai.ap.exemple.ch"}, None, 5003, "c1e")
        bloc = texte[texte.index("essai.ap.exemple.ch {"):]
        self.assertIn("@cle query cle=c1e", bloc)
        self.assertIn("respond @sans_cle 403", bloc)
        self.assertLess(bloc.index("respond @sans_cle 403"), bloc.index("reverse_proxy 127.0.0.1:5003"))

    def test_sans_adresse(self):
        self.assertNotIn("{", configuration("page", {}, None, 5001))
