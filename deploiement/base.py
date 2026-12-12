"""La base Postgres d'un OS qui dit base = "postgres". Elle porte le nom de son compte, et son rôle, du même nom,
en est le seul propriétaire ; il y entre par le socket de la machine, sans mot de passe. Aucun autre OS ne s'y
connecte.

Avant chaque mise en service, la base se copie sous le nom <base>.<commit>, celui de la version qu'elle servait :
la copie la remet si la nouvelle version ne part pas, ou par revenir --avec-la-base.
"""

from deploiement import machine


def sql(requete: str) -> str:
    """Joue une requête sous le compte postgres, superutilisateur de la machine. Les noms qu'elle porte sont validés :
    ni guillemet, ni point-virgule."""
    return machine.en_compte("postgres", ["psql", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-c", requete], cwd="/").stdout


def existe(nom: str) -> bool:
    return sql(f"select 1 from pg_database where datname = '{nom}'").strip() == "1"


def nom_de_copie(os_: str, commit: str) -> str:
    return f"{machine.compte(os_)}.{commit[:12]}"


def creer(os_: str) -> None:
    """Le rôle et la base de l'OS, s'ils manquent."""
    nom = machine.compte(os_)
    if sql(f"select 1 from pg_roles where rolname = '{nom}'").strip() != "1":
        sql(f'create role "{nom}" login')
    if not existe(nom):
        sql(f'create database "{nom}" owner "{nom}"')
        sql(f'revoke connect on database "{nom}" from public')


def copier(os_: str, commit: str) -> None:
    """Copie la base, que personne n'utilise, sous le nom de la version qu'elle servait."""
    copie = nom_de_copie(os_, commit)
    sql(f'drop database if exists "{copie}"')
    sql(f'create database "{copie}" template "{machine.compte(os_)}"')
    sql(f'revoke connect on database "{copie}" from public')


def remettre(os_: str, commit: str) -> None:
    """Remet la base telle que la copie de cette version l'a gardée ; ce qui y a été écrit depuis est perdu."""
    nom = machine.compte(os_)
    sql(f'drop database "{nom}" with (force)')
    sql(f'create database "{nom}" template "{nom_de_copie(os_, commit)}" owner "{nom}"')
    sql(f'revoke connect on database "{nom}" from public')


def elaguer_les_copies(os_: str, gardees: set[str]) -> None:
    """Efface les copies des versions qui ne sont plus sur la machine."""
    prefixe = f"{machine.compte(os_)}."
    for copie in sql(f"select datname from pg_database where starts_with(datname, '{prefixe}')").split():
        if copie.removeprefix(prefixe) not in {c[:12] for c in gardees}:
            sql(f'drop database "{copie}"')
