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

    def test_qui_livre_pousse_et_ouvre_des_apercus(self):
        for geste in ("pousser", "apercu"):
            autoriser("livrer", "", "page", geste)
            autoriser("livrer", "page", "page", geste)
        autoriser("livrer", "page", None, "aide")
        for geste in ("adresse", "creer", "secret", "revenir", "cle"):
            with self.assertRaises(Refus, msg=geste):
                autoriser("livrer", "", "page", geste)

    def test_les_cles_de_la_machine(self):
        autoriser("tenir", "", None, "cle")
        autoriser("tenir", "page", "page", "cle")
        for niveau, portee in (("tenir", "page"), ("livrer", "")):
            with self.assertRaises(Refus):
                autoriser(niveau, portee, None, "cle")

    def test_qui_livre_lit_l_etat_et_les_erreurs(self):
        autoriser("livrer", "", None, "etat")
        autoriser("livrer", "page", "page", "etat")
        autoriser("livrer", "page", "page", "erreurs")
        with self.assertRaises(Refus):
            autoriser("livrer", "page", None, "etat")

    def test_les_sauvegardes_et_la_surveillance_demandent_de_tenir(self):
        autoriser("tenir", "page", "page", "sauvegarde")
        autoriser("tenir", "", None, "surveillance")
        for geste in ("sauvegarde", "sauvegarder", "restaurer"):
            with self.assertRaises(Refus, msg=geste):
                autoriser("livrer", "", "page", geste)
        for niveau, portee in (("tenir", "page"), ("livrer", "")):
            with self.assertRaises(Refus):
                autoriser(niveau, portee, None, "surveillance")

    def test_qui_livre_relance_mais_ne_retire_pas(self):
        autoriser("livrer", "page", "page", "relancer")
        with self.assertRaises(Refus):
            autoriser("livrer", "", "page", "retirer")
        autoriser("tenir", "page", "page", "retirer")
