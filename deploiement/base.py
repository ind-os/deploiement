"""La base Postgres d'une instance qui dit base = "postgres". Le rôle de l'instance porte le nom de son compte Unix ; il
est le seul propriétaire de sa base et y entre par le socket de la machine, sans mot de passe. Aucun autre compte ne
s'y connecte. La base d'un OS porte le nom de son compte, os-<os> ; celle d'un aperçu, ap-<os>.<aperçu>.

Avant chaque mise en service, la base se copie sous le nom <base>.<commit>, celui de la version qu'elle servait :
la copie la remet si la nouvelle version ne part pas, ou par revenir --avec-la-base.
"""

from deploiement import Refus, machine
from deploiement.machine import Instance

# Postgres tronque un nom au-delà de 63 octets.
LONGUEUR = 63
COMMIT = 12


def sql(requete: str) -> str:
    """Joue une requête sous le compte postgres, superutilisateur de la machine. Les noms qu'elle porte sont validés :
    ni guillemet, ni point-virgule."""
    commande = ["psql", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-c", requete]
    return machine.en_compte("postgres", commande, cwd="/").stdout


def existe(nom: str) -> bool:
    return sql(f"select 1 from pg_database where datname = '{nom}'").strip() == "1"


def nom_de_copie(instance: Instance, commit: str) -> str:
    return f"{instance.base}.{commit[:COMMIT]}"


def verifier_le_nom(instance: Instance) -> None:
    if len(instance.base) + 1 + COMMIT > LONGUEUR:
        raise Refus(f"Le nom {instance.apercu} est trop long pour la base d'un aperçu de l'OS {instance.os}.")


def creer(instance: Instance, nom: str | None = None) -> bool:
    """Le rôle et la base de l'instance, ou une autre base à son compte, s'ils manquent. Rend vrai si la base naît."""
    verifier_le_nom(instance)
    nom = nom or instance.base
    if sql(f"select 1 from pg_roles where rolname = '{instance.compte}'").strip() != "1":
        sql(f'create role "{instance.compte}" login')
    if existe(nom):
        return False
    sql(f'create database "{nom}" owner "{instance.compte}"')
    sql(f'revoke connect on database "{nom}" from public')
    return True


def remplacer(instance: Instance, nom: str) -> None:
    """La base de l'instance devient celle qui porte ce nom ; l'ancienne s'efface."""
    sql(f'drop database if exists "{instance.base}" with (force)')
    sql(f'alter database "{nom}" rename to "{instance.base}"')


def copier(instance: Instance, commit: str) -> None:
    """Copie la base, que personne n'utilise, sous le nom de la version qu'elle servait."""
    copie = nom_de_copie(instance, commit)
    sql(f'drop database if exists "{copie}"')
    sql(f'create database "{copie}" template "{instance.base}" owner "{instance.compte}"')
    sql(f'revoke connect on database "{copie}" from public')


def remettre(instance: Instance, commit: str) -> None:
    """Remet la base telle que la copie de cette version l'a gardée ; ce qui y a été écrit depuis est perdu."""
    sql(f'drop database "{instance.base}" with (force)')
    sql(f'create database "{instance.base}" template "{nom_de_copie(instance, commit)}" owner "{instance.compte}"')
    sql(f'revoke connect on database "{instance.base}" from public')


def copies(instance: Instance) -> list[str]:
    return sql(f"select datname from pg_database where starts_with(datname, '{instance.base}.')").split()


def elaguer_les_copies(instance: Instance, gardees: set[str]) -> None:
    """Efface les copies des versions qui ne sont plus sur la machine."""
    for copie in copies(instance):
        if copie.removeprefix(f"{instance.base}.") not in {c[:COMMIT] for c in gardees}:
            sql(f'drop database "{copie}" with (force)')


def effacer(instance: Instance) -> None:
    """Efface la base de l'instance et ses copies."""
    for nom in [*copies(instance), instance.base]:
        sql(f'drop database if exists "{nom}" with (force)')


def effacer_le_role(compte: str) -> None:
    """Efface chaque base d'un compte, puis son rôle. Chacune porte son nom : <compte>, ou <compte>.<suite> pour
    une copie, la base d'un aperçu et ses copies."""
    for nom in sql(f"select datname from pg_database where datname = '{compte}' "
                   f"or starts_with(datname, '{compte}.')").split():
        sql(f'drop database "{nom}" with (force)')
    sql(f'drop role if exists "{compte}"')
