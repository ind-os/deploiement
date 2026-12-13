import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploiement import Refus, sauvegardes
from deploiement.machine import Instance

EN_SERVICE = "a" * 40
REGLES = {"lancer": "./serveur", "base": "postgres", "avant": "./migrer"}


class Restaurer(unittest.TestCase):
    """Ce que la restauration remet, l'OS arrêté, avec des doublures à la place du système : une étape qui échoue
    laisse la version en service repartir, et le refus dit ce qui est remis."""

    def setUp(self):
        self.instance = Instance("monos")
        self.service = self.enterContext(mock.patch.object(sauvegardes, "service"))
        self.mise_en_service = self.enterContext(mock.patch.object(sauvegardes, "mise_en_service"))
        self.mise_en_service.en_service.return_value = EN_SERVICE
        self.mise_en_service.lire_regles.return_value = REGLES
        self.joues = []
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def etape(self, nom, refus=None):
        def jouer():
            self.joues.append(nom)
            if refus:
                raise Refus(refus)
        return nom, jouer

    def remettre(self, *etapes):
        sauvegardes.remettre(self.instance, list(etapes), "La restauration")

    def test_chaque_etape_se_joue_l_os_arrete(self):
        self.remettre(self.etape(sauvegardes.BASE), self.etape("ses secrets et ses adresses"))
        self.service.arreter.assert_called_once_with(self.instance)
        self.assertEqual(self.joues, [sauvegardes.BASE, "ses secrets et ses adresses"])
        # Le redémarrage appartient à restaurer, après avoir tout remis.
        self.mise_en_service.activer.assert_not_called()

    def test_des_donnees_qui_echouent_relancent_la_version_en_service(self):
        with self.assertRaises(Refus) as refus:
            self.remettre(self.etape(sauvegardes.BASE), self.etape("son dossier donnees", "rsync échoue"),
                          self.etape("ses secrets et ses adresses"))
        message = str(refus.exception)
        self.assertIn("s'arrête : rsync échoue", message)
        self.assertIn("Remis : sa base.", message)
        self.assertIn("Interrompu en route : son dossier donnees.", message)
        self.assertIn("Pas remis : ses secrets et ses adresses.", message)
        self.assertIn("tourne à nouveau, sur aaaaaaa", message)
        self.assertEqual(self.joues, [sauvegardes.BASE, "son dossier donnees"])
        # La base remplacée le reste : avant se joue sur elle.
        self.mise_en_service.activer.assert_called_once_with(self.instance, EN_SERVICE, REGLES, avant=True)

    def test_sans_base_touchee_avant_ne_se_joue_pas(self):
        with self.assertRaises(Refus) as refus:
            self.remettre(self.etape("son dossier donnees", "rsync échoue"), self.etape("ses secrets et ses adresses"))
        self.assertIn("Rien n'est remis.", str(refus.exception))
        self.mise_en_service.activer.assert_called_once_with(self.instance, EN_SERVICE, REGLES, avant=False)

    def test_un_arret_qui_echoue_ne_remet_rien_et_relance(self):
        self.service.arreter.side_effect = Refus("l'arrêt échoue")
        with self.assertRaises(Refus) as refus:
            self.remettre(self.etape(sauvegardes.BASE), self.etape("ses secrets et ses adresses"))
        message = str(refus.exception)
        self.assertIn("s'arrête : l'arrêt échoue", message)
        self.assertIn("Rien n'est remis.", message)
        self.assertIn("Pas remis : sa base, ses secrets et ses adresses.", message)
        self.assertEqual(self.joues, [])
        self.mise_en_service.activer.assert_called_once_with(self.instance, EN_SERVICE, REGLES, avant=False)

    def test_une_version_qui_ne_repart_pas_se_dit_avec_l_erreur_d_origine(self):
        self.mise_en_service.activer.side_effect = Refus("ne démarre pas")
        with self.assertRaises(Refus) as refus:
            self.remettre(self.etape(sauvegardes.BASE, "la base échoue"))
        message = str(refus.exception)
        self.assertIn("s'arrête : la base échoue", message)
        self.assertIn("Interrompu en route : sa base.", message)
        self.assertIn("est arrêté : aaaaaaa ne repart pas : ne démarre pas", message)
        self.assertIn("monos relancer", message)

    def test_sans_version_en_service_rien_ne_repart(self):
        self.mise_en_service.en_service.return_value = None
        with self.assertRaisesRegex(Refus, "n'a pas de version en service"):
            self.remettre(self.etape(sauvegardes.BASE, "la base échoue"))
        self.mise_en_service.activer.assert_not_called()


class LireLInstantane(unittest.TestCase):
    """La lecture du dépôt, restic remplacé par une doublure : unlock efface les verrous périmés avant restore."""

    def setUp(self):
        dossiers = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (dossiers / "monos").mkdir()
        self.enterContext(mock.patch.object(sauvegardes.machine, "DOSSIERS", dossiers))
        self.restic = self.enterContext(mock.patch.object(sauvegardes, "restic"))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def test_unlock_se_joue_avant_restore(self):
        self.restic.side_effect = lambda os_, *etape: mock.Mock(returncode=0 if etape[0] == "unlock" else 1,
                                                                stderr="lecture refusée")
        with self.assertRaisesRegex(Refus, "restic restore échoue : lecture refusée"):
            sauvegardes.restaurer("monos", "latest")
        self.assertEqual([appel.args[1] for appel in self.restic.call_args_list], ["unlock", "restore"])

    def test_un_unlock_qui_echoue_ne_lit_rien(self):
        self.restic.return_value = mock.Mock(returncode=1, stderr="dépôt injoignable")
        with self.assertRaisesRegex(Refus, "restic unlock échoue : dépôt injoignable"):
            sauvegardes.restaurer("monos", "latest")
        self.assertEqual(self.restic.call_count, 1)
