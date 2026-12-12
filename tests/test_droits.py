import unittest

from deploiement import Refus
from deploiement.droits import autoriser


class Droits(unittest.TestCase):
    def test_qui_tient_la_machine_joue_tout(self):
        for geste in ("aide", "creer", "pousser", "adresse"):
            autoriser("tenir", "", "page", geste)

    def test_qui_tient_un_os_ne_cree_rien_et_ne_touche_pas_aux_autres(self):
        autoriser("tenir", "page", "page", "adresse")
        with self.assertRaises(Refus):
            autoriser("tenir", "page", "page", "creer")
        with self.assertRaises(Refus):
            autoriser("tenir", "page", "autre", "pousser")

    def test_qui_livre_pousse_seulement(self):
        autoriser("livrer", "", "page", "pousser")
        autoriser("livrer", "page", "page", "pousser")
        autoriser("livrer", "page", None, "aide")
        for geste in ("adresse", "creer", "secret", "revenir"):
            with self.assertRaises(Refus, msg=geste):
                autoriser("livrer", "", "page", geste)
