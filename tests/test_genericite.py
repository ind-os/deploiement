import re
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
MOTS_D_UN_FRAMEWORK = re.compile(r"\b(npm|node|github|modules|sites)\b", re.IGNORECASE)


class Genericite(unittest.TestCase):
    def test_le_code_ne_sait_rien_du_code_d_un_os(self):
        fichiers = [RACINE / "bin" / "deploiement", *RACINE.joinpath("deploiement").glob("*.py"),
                    *RACINE.joinpath("crochets").iterdir()]
        for fichier in fichiers:
            for numero, ligne in enumerate(fichier.read_text().splitlines(), 1):
                self.assertIsNone(MOTS_D_UN_FRAMEWORK.search(ligne), f"{fichier.relative_to(RACINE)}:{numero}")
