import contextlib
import io
import unittest
from unittest import mock

from deploiement import Refus, mise_en_service
from deploiement.machine import Instance

ANCIENNE, NOUVELLE = "a" * 40, "b" * 40
REGLES = {"lancer": "./serveur", "base": "postgres"}


class Bascule(unittest.TestCase):
    """La bascule d'une version à l'autre, avec des doublures à la place du système : ce qui échoue, à chaque étape,
    laisse l'ancienne version en service."""

    def setUp(self):
        self.instance = Instance("monos")
        self.doublures = {}
        for nom, cible in (("service", "service"), ("base", "base")):
            self.doublures[nom] = self.enterContext(mock.patch.object(mise_en_service, cible))
        for nom in ("activer", "desactiver", "preparer_la_base", "lire_regles", "en_service"):
            self.doublures[nom] = self.enterContext(mock.patch.object(mise_en_service, nom))
        self.doublures["en_service"].return_value = ANCIENNE
        self.doublures["lire_regles"].return_value = REGLES
        self.doublures["base"].existe.return_value = True
        self.doublures["preparer_la_base"].return_value = False
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))

    def basculer(self):
        mise_en_service.basculer(self.instance, NOUVELLE, REGLES)

    def test_la_bascule_qui_reussit(self):
        self.basculer()
        self.doublures["base"].copier.assert_called_once_with(self.instance, ANCIENNE)
        self.doublures["activer"].assert_called_once_with(self.instance, NOUVELLE, REGLES, avant=True)
        self.doublures["base"].remettre.assert_not_called()

    def test_une_copie_de_la_base_qui_echoue_relance_l_ancienne(self):
        self.doublures["base"].copier.side_effect = Refus("la copie échoue")
        with self.assertRaisesRegex(Refus, "tourne comme avant"):
            self.basculer()
        self.doublures["activer"].assert_called_once_with(self.instance, ANCIENNE, REGLES, avant=False)
        self.doublures["base"].remettre.assert_not_called()

    def test_un_arret_qui_echoue_relance_l_ancienne(self):
        self.doublures["service"].arreter.side_effect = Refus("l'arrêt échoue")
        with self.assertRaisesRegex(Refus, "tourne comme avant"):
            self.basculer()
        self.doublures["activer"].assert_called_once_with(self.instance, ANCIENNE, REGLES, avant=False)

    def test_une_version_qui_ne_demarre_pas_remet_la_base(self):
        self.doublures["activer"].side_effect = [Refus("ne démarre pas"), None]
        with self.assertRaisesRegex(Refus, "avec sa base d'avant"):
            self.basculer()
        self.doublures["base"].remettre.assert_called_once_with(self.instance, ANCIENNE)
        self.assertEqual(self.doublures["activer"].call_args.args, (self.instance, ANCIENNE, REGLES))

    def test_une_base_neuve_s_efface(self):
        self.doublures["en_service"].return_value = None
        self.doublures["preparer_la_base"].return_value = True
        self.doublures["activer"].side_effect = Refus("ne démarre pas")
        with self.assertRaisesRegex(Refus, "aucune version en service"):
            self.basculer()
        self.doublures["base"].effacer.assert_called_once_with(self.instance)
        self.doublures["desactiver"].assert_called_once_with(self.instance)


class Recevoir(unittest.TestCase):
    def test_main_se_met_en_service_en_dernier(self):
        envoyes = []
        with mock.patch.object(mise_en_service, "lire_les_branches",
                               return_value=("monos", [("main", "1" * 40, False), ("essai", "2" * 40, False)])), \
                mock.patch.object(mise_en_service, "apercu_de", return_value=Instance("monos", "essai")), \
                mock.patch.object(mise_en_service, "envoyer",
                                  side_effect=lambda commit, commande: envoyes.append(commande[-1]) or True):
            mise_en_service.recevoir()
        self.assertEqual(envoyes, ["essai", "1" * 40])
