import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploiement import Refus, importation, sauvegardes
from deploiement.machine import Instance

EN_SERVICE = "a" * 40


def entree(octets: bytes, terminal: bool = False) -> mock.Mock:
    """Une entrée standard : un terminal, ou un tube qui porte ces octets."""
    return mock.Mock(isatty=mock.Mock(return_value=terminal), buffer=io.BytesIO(octets))


class Importer(unittest.TestCase):
    """L'import, avec des doublures à la place du système : ce qui se lit avant l'arrêt, et ce qui repart après."""

    def setUp(self):
        self.dossiers = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.dossiers / "monos").mkdir()
        self.enterContext(mock.patch.object(importation.machine, "DOSSIERS", self.dossiers))
        self.enterContext(mock.patch.object(importation.machine, "donner"))
        self.mise_en_service = self.enterContext(mock.patch.object(importation, "mise_en_service"))
        self.mise_en_service.en_service.return_value = None
        self.remettre = self.enterContext(mock.patch.object(sauvegardes, "remettre"))
        self.repartir = self.enterContext(mock.patch.object(sauvegardes, "repartir", return_value="repart"))
        self.lire_la_base = self.enterContext(mock.patch.object(sauvegardes, "lire_la_base",
                                                                return_value="os-monos.restauration"))
        self.sortie = self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def stdin(self, octets: bytes, terminal: bool = False):
        self.enterContext(mock.patch.object(importation.sys, "stdin", entree(octets, terminal)))

    def test_un_terminal_se_refuse_avec_la_commande(self):
        self.stdin(b"", terminal=True)
        with self.assertRaisesRegex(Refus, r"pg_dump -Fc <base> \| ssh deploiement@<machine> monos importer base"):
            importation.importer("monos", ["base"])
        self.remettre.assert_not_called()

    def test_une_entree_vide_se_refuse_avec_la_commande(self):
        self.stdin(b"")
        with self.assertRaisesRegex(Refus, r"vide.*tar -C <dossier> -c \. \| ssh deploiement@<machine> monos importer"):
            importation.importer("monos", ["donnees"])
        self.remettre.assert_not_called()

    def test_la_version_en_service_dit_base(self):
        self.mise_en_service.en_service.return_value = EN_SERVICE
        self.mise_en_service.lire_regles.return_value = {"lancer": "./serveur"}
        self.stdin(b"copie")
        with self.assertRaisesRegex(Refus, "ne dit pas base"):
            importation.importer("monos", ["base"])
        self.lire_la_base.assert_not_called()

    def test_la_base_se_lit_avant_l_arret_puis_avant_se_joue(self):
        self.stdin(b"x" * (3 * importation.BLOC + 5))
        lue = {}
        self.lire_la_base.side_effect = lambda instance, copie: lue.update(octets=copie.read_bytes()) or "lue"
        importation.importer("monos", ["base"])
        self.assertEqual(len(lue["octets"]), 3 * importation.BLOC + 5)
        (instance, etapes, geste), _ = self.remettre.call_args
        self.assertEqual([nom for nom, _ in etapes], [sauvegardes.BASE])
        self.assertEqual(geste, "L'import de la base")
        self.repartir.assert_called_once_with(Instance("monos"), avant=True)
        self.assertIn("La base de l'OS monos est importée.", self.sortie.getvalue())
        self.assertFalse((self.dossiers / "monos" / ".importation").exists())

    def test_une_copie_illisible_n_arrete_rien(self):
        self.stdin(b"illisible")
        self.lire_la_base.side_effect = Refus("pg_restore échoue : input file does not appear to be a valid archive")
        with self.assertRaisesRegex(Refus, "pg_restore échoue"):
            importation.importer("monos", ["base"])
        self.remettre.assert_not_called()
        self.assertFalse((self.dossiers / "monos" / ".importation").exists())

    def test_une_version_qui_ne_repart_pas_dit_que_la_base_est_importee(self):
        self.stdin(b"copie")
        self.repartir.side_effect = Refus("L'OS monos est arrêté : aaaaaaa ne repart pas : avant échoue")
        with self.assertRaises(Refus) as refus:
            importation.importer("monos", ["base"])
        self.assertIn("La base de l'OS monos est importée.\nL'OS monos est arrêté", str(refus.exception))

    def test_une_archive_illisible_n_arrete_rien(self):
        self.stdin(b"illisible")
        self.enterContext(mock.patch.object(importation, "ouvrir_l_archive",
                                            side_effect=Refus("L'archive ne s'ouvre pas")))
        with self.assertRaisesRegex(Refus, "ne s'ouvre pas"):
            importation.importer("monos", ["donnees"])
        self.remettre.assert_not_called()
        self.assertFalse((self.dossiers / "monos" / ".donnees-importees").exists())

    def test_les_donnees_repartent_sans_avant(self):
        self.stdin(b"archive")
        self.enterContext(mock.patch.object(importation, "ouvrir_l_archive"))
        importation.importer("monos", ["donnees"])
        (instance, etapes, geste), _ = self.remettre.call_args
        self.assertEqual([nom for nom, _ in etapes], [importation.DONNEES])
        self.repartir.assert_called_once_with(Instance("monos"), avant=False)
        self.assertIn("Le dossier donnees de l'OS monos est importé.", self.sortie.getvalue())


class VerifierLeDossier(unittest.TestCase):
    """Ce que l'archive a posé, dans un dossier provisoire."""

    def setUp(self):
        self.dossier = Path(self.enterContext(tempfile.TemporaryDirectory())) / "importees"
        (self.dossier / "sous").mkdir(parents=True)
        (self.dossier / "sous" / "fichier.txt").write_text("texte")

    def test_des_fichiers_des_dossiers_et_des_liens_dedans_passent(self):
        (self.dossier / "lien").symlink_to("sous/fichier.txt")
        (self.dossier / "sous" / "remonte").symlink_to("..")
        importation.verifier_le_dossier(self.dossier)

    def test_un_lien_qui_sort_refuse_l_archive(self):
        for cible in ("/etc/passwd", "../..", "../../importees-voisin"):
            with self.subTest(cible=cible):
                lien = self.dossier / "sous" / "sortie"
                lien.unlink(missing_ok=True)
                lien.symlink_to(cible)
                with self.assertRaisesRegex(Refus, "sous/sortie de l'archive mène hors du dossier"):
                    importation.verifier_le_dossier(self.dossier)

    def test_un_fichier_setuid_refuse_l_archive(self):
        (self.dossier / "sous" / "fichier.txt").chmod(0o4755)
        with self.assertRaisesRegex(Refus, "setuid"):
            importation.verifier_le_dossier(self.dossier)

    def test_un_tube_refuse_l_archive(self):
        os.mkfifo(self.dossier / "tube")
        with self.assertRaisesRegex(Refus, "ni un fichier"):
            importation.verifier_le_dossier(self.dossier)


class RemplacerLesDonnees(unittest.TestCase):
    """Le remplacement du dossier donnees, dans un dossier provisoire à la place de /srv/deploiement."""

    def setUp(self):
        dossiers = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(importation.machine, "DOSSIERS", dossiers))
        self.instance = Instance("monos")
        self.instance.donnees.mkdir(parents=True)
        (self.instance.donnees / "ancien.txt").write_text("ancien")
        self.neuves = self.instance.dossier / ".donnees-importees"
        self.neuves.mkdir(mode=0o755)
        (self.neuves / "neuf.txt").write_text("neuf")
        self.ancien = self.instance.dossier / ".donnees-remplacees"

    def test_le_dossier_importe_prend_la_place(self):
        importation.remplacer_les_donnees(self.instance, self.neuves, self.ancien)
        self.assertEqual(sorted(p.name for p in self.instance.donnees.iterdir()), ["neuf.txt"])
        self.assertEqual(self.instance.donnees.stat().st_mode & 0o777, 0o700)
        self.assertTrue((self.ancien / "ancien.txt").exists())

    def test_un_remplacement_qui_echoue_laisse_l_ancien_en_place(self):
        self.neuves.rename(self.neuves.with_name("ailleurs"))
        with self.assertRaisesRegex(Refus, "ne se remplace pas"):
            importation.remplacer_les_donnees(self.instance, self.neuves, self.ancien)
        self.assertEqual(sorted(p.name for p in self.instance.donnees.iterdir()), ["ancien.txt"])
