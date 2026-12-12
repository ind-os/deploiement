import io
import sys
import unittest
from unittest import mock

from deploiement.principal import relayer


class Relayer(unittest.TestCase):
    def test_la_sortie_d_erreur_part_en_avertissement(self):
        sortie = io.BytesIO()
        with mock.patch.object(sys, "stderr", mock.Mock(buffer=sortie)):
            code = relayer(["sh", "-c", "echo une >&2; echo deux >&2; exit 3"], {"PATH": "/usr/bin:/bin"})
        self.assertEqual(code, 3)
        self.assertEqual(sortie.getvalue(), b"<4>une\n<4>deux\n")
