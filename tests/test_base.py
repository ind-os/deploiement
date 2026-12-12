import unittest
from unittest import mock

from deploiement import base
from deploiement.machine import Instance

COMMIT = "a" * 40


class Base(unittest.TestCase):
    """Les requêtes que l'outil fait jouer à Postgres, avec une doublure à la place de psql."""

    def setUp(self):
        self.sql = self.enterContext(mock.patch.object(base, "sql", return_value=""))

    def requetes(self) -> list[str]:
        return [appel.args[0] for appel in self.sql.call_args_list]

    def test_la_copie_appartient_au_role_de_l_instance(self):
        base.copier(Instance("monos"), COMMIT)
        self.assertIn('create database "os-monos.aaaaaaaaaaaa" template "os-monos" owner "os-monos"', self.requetes())
        base.copier(Instance("monos", "essai"), COMMIT)
        self.assertIn('create database "ap-monos.essai.aaaaaaaaaaaa" template "ap-monos.essai" owner "ap-monos"',
                      self.requetes())

    def test_effacer_le_role_efface_chaque_base_qui_porte_son_nom(self):
        self.sql.side_effect = lambda requete: "os-monos\nos-monos.aaaaaaaaaaaa\n" if "select" in requete else ""
        base.effacer_le_role("os-monos")
        lecture, *effacements = self.requetes()
        self.assertIn("datname = 'os-monos' or starts_with(datname, 'os-monos.')", lecture)
        self.assertEqual(effacements, ['drop database "os-monos" with (force)',
                                       'drop database "os-monos.aaaaaaaaaaaa" with (force)',
                                       'drop role if exists "os-monos"'])
