import base64
import hashlib
import unittest

from deploiement import Refus, cles

CORPS = base64.b64encode(b"\x00\x00\x00\x0bssh-ed25519" + bytes(range(32))).decode()
MANU = f"ssh-ed25519 {CORPS} manu@mac"
ROBOT = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGFiY2RlZmdoaWprbG1ub3BxcnN0dXZ3eHl6MDEyMzQ1 robot"
FICHIER = f"""# une ligne posée à la main reste
command="/opt/deploiement/bin/deploiement entree tenir",restrict,pty {MANU}
"""


class Cles(unittest.TestCase):
    def test_lire(self):
        [manu] = cles.lire(FICHIER)
        self.assertEqual((manu.niveau, manu.os, manu.commentaire), ("tenir", None, "manu@mac"))
        empreinte = base64.b64encode(hashlib.sha256(base64.b64decode(CORPS)).digest()).decode().rstrip("=")
        self.assertEqual(manu.empreinte, f"SHA256:{empreinte}")

    def test_autoriser_pour_un_os(self):
        toutes, robot = cles.autoriser(cles.lire(FICHIER), "page", ["livrer", *ROBOT.split()])
        self.assertEqual((robot.niveau, robot.os), ("livrer", "page"))
        self.assertIn('entree livrer page",restrict ssh-ed25519', robot.ligne())
        self.assertEqual(len(toutes), 2)

    def test_une_cle_autorisee_ailleurs_ne_change_que_par_la_machine(self):
        with self.assertRaises(Refus):
            cles.autoriser(cles.lire(FICHIER), "page", ["livrer", MANU])

    def test_la_machine_garde_une_cle_qui_la_tient(self):
        [manu] = cles.lire(FICHIER)
        with self.assertRaises(Refus):
            cles.retirer([manu], None, manu.empreinte)
        with self.assertRaises(Refus):
            cles.autoriser([manu], None, ["livrer", MANU])
        toutes, _ = cles.autoriser([manu], None, ["tenir", *ROBOT.split()])
        self.assertEqual(len(cles.retirer(toutes, None, manu.empreinte)), 1)

    def test_retirer_pour_un_os(self):
        toutes, robot = cles.autoriser(cles.lire(FICHIER), "page", ["livrer", ROBOT])
        with self.assertRaises(Refus):
            cles.retirer(toutes, "autre", robot.empreinte)
        self.assertEqual(len(cles.retirer(toutes, "page", robot.empreinte)), 1)
