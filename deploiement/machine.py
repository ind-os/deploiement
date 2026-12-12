"""Les places de l'outil sur la machine, et ce qu'il y fait du système : comptes, dossiers, Caddy.

  /opt/deploiement                  une copie Git de ce dépôt : le code qui tourne
  /srv/deploiement                  le dossier du compte deploiement, par qui entrent les clés
  /srv/deploiement/.ssh             ses clés, chacune avec sa commande forcée, que seul root écrit
  /srv/deploiement/<os>/depot.git   le dépôt nu de l'OS, au compte deploiement
  /srv/deploiement/<os>/versions    les versions de l'OS, une par commit, au compte de l'OS
  /srv/deploiement/<os>/courante    le lien vers la version en service
  /srv/deploiement/<os>/servi       le lien vers le dossier qu'elle sert
  /etc/deploiement/<os>             ce qui est posé sur la machine pour l'OS : ses adresses
  /etc/caddy/deploiement/<os>.caddy les adresses de l'OS dans Caddy
"""

import fcntl
import os
import pwd
import subprocess
from contextlib import contextmanager
from pathlib import Path

from deploiement import Refus

CODE = Path(__file__).resolve().parent.parent
PROGRAMME = CODE / "bin" / "deploiement"
CROCHETS = CODE / "crochets"
COMPTE = "deploiement"
DOSSIERS = Path("/srv/deploiement")
CLES = DOSSIERS / ".ssh" / "authorized_keys"
REGLAGES = Path("/etc/deploiement")
CADDYFILE = Path("/etc/caddy/Caddyfile")
CADDY = Path("/etc/caddy/deploiement")
SUDOERS = Path("/etc/sudoers.d/deploiement")
# Les versions gardées sur la machine, celle en service comprise.
VERSIONS_GARDEES = 3


def compte(os_: str) -> str:
    return f"os-{os_}"


def dossier(os_: str) -> Path:
    return DOSSIERS / os_


def depot(os_: str) -> Path:
    return dossier(os_) / "depot.git"


def versions(os_: str) -> Path:
    return dossier(os_) / "versions"


def reglages(os_: str) -> Path:
    return REGLAGES / os_


def existe(os_: str) -> bool:
    """Un OS existe dès que creer a fini : ses réglages naissent en dernier."""
    return reglages(os_).is_dir()


def exiger(os_: str) -> None:
    if not existe(os_):
        raise Refus(f"L'OS {os_} n'existe pas sur cette machine : ssh deploiement@<machine> {os_} creer")


def exiger_root() -> None:
    if os.geteuid() != 0:
        raise Refus("À jouer en root.")


def jouer(commande: list, **options) -> subprocess.CompletedProcess:
    """Joue une commande du système ; son échec arrête le geste et dit sa sortie d'erreur."""
    resultat = subprocess.run([str(mot) for mot in commande], capture_output=True, text=True, **options)
    if resultat.returncode != 0:
        raise Refus(f"{' '.join(str(mot) for mot in commande)} échoue : {resultat.stderr.strip()}")
    return resultat


def en_compte(nom: str, commande: list, **options) -> subprocess.CompletedProcess:
    """Joue une commande sous un autre compte que root : tout ce qui touche au contenu d'un dépôt passe par là."""
    return jouer(["runuser", "-u", nom, "--", *commande], umask=0o022, **options)


def compte_existe(nom: str) -> bool:
    try:
        pwd.getpwnam(nom)
        return True
    except KeyError:
        return False


@contextmanager
def verrou(os_: str):
    """Un seul geste à la fois sur un OS : un push et une adresse posée s'attendent."""
    with open(reglages(os_) / ".verrou", "w") as fichier:
        fcntl.flock(fichier, fcntl.LOCK_EX)
        yield


def ecrire(chemin: Path, texte: str, mode: int = 0o644) -> None:
    """Écrit un fichier d'un coup : qui le lit voit l'ancien ou le nouveau, jamais un fichier à moitié écrit."""
    provisoire = chemin.with_name(f".{chemin.name}.neuf")
    provisoire.write_text(texte)
    provisoire.chmod(mode)
    provisoire.replace(chemin)


def remplacer_lien(chemin: Path, cible: Path) -> None:
    """Fait pointer un lien vers sa cible d'un coup, par un renommage."""
    provisoire = chemin.with_name(f".{chemin.name}.neuf")
    provisoire.unlink(missing_ok=True)
    provisoire.symlink_to(cible)
    provisoire.replace(chemin)


def lire_adresses(os_: str) -> dict[str, str]:
    """Les adresses de l'OS, une par ligne : <domaine> pour celle d'un OS qui ne les nomme pas, <nom>=<domaine>."""
    fichier = reglages(os_) / "adresses"
    if not fichier.exists():
        return {}
    return dict(ligne.rpartition("=")[::2] for ligne in fichier.read_text().split())


def ecrire_adresses(os_: str, adresses: dict[str, str]) -> None:
    lignes = (f"{nom}={domaine}" if nom else domaine for nom, domaine in sorted(adresses.items()))
    ecrire(reglages(os_) / "adresses", "".join(f"{ligne}\n" for ligne in lignes))


def tous_les_os() -> list[str]:
    return sorted(d.name for d in REGLAGES.iterdir() if d.is_dir()) if REGLAGES.is_dir() else []


def recharger_caddy(os_: str, texte: str) -> None:
    """Écrit le fichier Caddy de l'OS et recharge Caddy. Si Caddy refuse, l'ancien fichier revient et Caddy garde la
    configuration qu'il servait."""
    fichier = CADDY / f"{os_}.caddy"
    avant = fichier.read_text() if fichier.exists() else None
    ecrire(fichier, texte)
    resultat = subprocess.run(["caddy", "reload", "--config", str(CADDYFILE)], capture_output=True, text=True)
    if resultat.returncode != 0:
        if avant is None:
            fichier.unlink()
        else:
            ecrire(fichier, avant)
        raise Refus(f"Caddy refuse la configuration : {resultat.stderr.strip()}")
