"""Les places de l'outil sur la machine, et ce qu'il y fait du système : comptes, dossiers, environnement, Caddy.

  /opt/deploiement                    une copie Git de ce dépôt : le code qui tourne
  /srv/deploiement                    le dossier du compte deploiement, par qui entrent les clés
  /srv/deploiement/.ssh               ses clés, chacune avec sa commande forcée, que seul root écrit
  /srv/deploiement/<os>/depot.git     le dépôt nu de l'OS, au compte deploiement
  /srv/deploiement/<os>/versions      les versions de l'OS, une par commit, au compte de l'OS
  /srv/deploiement/<os>/courante      le lien vers la version en service
  /srv/deploiement/<os>/servi         le lien vers le dossier qu'elle sert, pour un OS qui sert un dossier
  /srv/deploiement/<os>/donnees       le dossier gardé d'une version à l'autre
  /srv/deploiement/<os>/compte        le dossier du compte de l'OS : ses outils, installés par mise, et ses caches
  /etc/deploiement/<os>               ce qui est posé sur la machine pour l'OS : adresses, port, secrets, historique
  /etc/caddy/deploiement/<os>.caddy   les adresses de l'OS dans Caddy
  /etc/systemd/system/deploiement-<os>.service   le programme d'un OS qui se lance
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
SOCKET_POSTGRES = "/var/run/postgresql"
# Le premier port donné à un OS ; chaque OS a le sien, qu'il garde.
PREMIER_PORT = 5001
# Les versions gardées sur la machine, celle en service comprise.
VERSIONS_GARDEES = 3


def compte(os_: str) -> str:
    """Le compte Unix de l'OS, qui est aussi son rôle Postgres et le nom de sa base."""
    return f"os-{os_}"


def dossier(os_: str) -> Path:
    return DOSSIERS / os_


def depot(os_: str) -> Path:
    return dossier(os_) / "depot.git"


def versions(os_: str) -> Path:
    return dossier(os_) / "versions"


def maison(os_: str) -> Path:
    return dossier(os_) / "compte"


def donnees(os_: str) -> Path:
    return dossier(os_) / "donnees"


def reglages(os_: str) -> Path:
    return REGLAGES / os_


def unite(os_: str) -> str:
    return f"deploiement-{os_}.service"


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


def preparer_les_dossiers(os_: str) -> None:
    """Les dossiers de l'OS qui sont à son compte ; chacun déjà là reste tel quel."""
    nom = compte(os_)
    for chemin, mode in ((versions(os_), 0o755), (maison(os_), 0o700), (donnees(os_), 0o700)):
        if not chemin.is_dir():
            chemin.mkdir(mode=mode)
            jouer(["chown", f"{nom}:{nom}", chemin])


@contextmanager
def verrou(os_: str):
    """Un seul geste à la fois sur un OS : un push, une adresse posée ou un secret s'attendent."""
    with open(reglages(os_) / ".verrou", "w") as fichier:
        fcntl.flock(fichier, fcntl.LOCK_EX)
        yield


def ecrire(chemin: Path, texte: str, mode: int = 0o644, groupe: str | None = None) -> None:
    """Écrit un fichier d'un coup : qui le lit voit l'ancien ou le nouveau, jamais un fichier à moitié écrit."""
    provisoire = chemin.with_name(f".{chemin.name}.neuf")
    provisoire.unlink(missing_ok=True)
    with open(os.open(provisoire, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "w") as fichier:
        if groupe:
            os.fchown(fichier.fileno(), 0, pwd.getpwnam(groupe).pw_gid)
        fichier.write(texte)
    provisoire.replace(chemin)


def remplacer_lien(chemin: Path, cible: Path) -> None:
    """Fait pointer un lien vers sa cible d'un coup, par un renommage."""
    provisoire = chemin.with_name(f".{chemin.name}.neuf")
    provisoire.unlink(missing_ok=True)
    provisoire.symlink_to(cible)
    provisoire.replace(chemin)


def lire_paires(fichier: Path) -> dict[str, str]:
    """Un fichier de paires, une par ligne : <nom>=<valeur>, ou <valeur> seule pour un nom vide."""
    if not fichier.exists():
        return {}
    paires = {}
    for ligne in fichier.read_text().splitlines():
        if ligne:
            nom, _, valeur = ligne.partition("=") if "=" in ligne else ("", "", ligne)
            paires[nom] = valeur
    return paires


def ecrire_paires(fichier: Path, paires: dict[str, str], mode: int = 0o644, groupe: str | None = None) -> None:
    lignes = (f"{nom}={valeur}" if nom else valeur for nom, valeur in sorted(paires.items()))
    ecrire(fichier, "".join(f"{ligne}\n" for ligne in lignes), mode, groupe)


def lire_adresses(os_: str) -> dict[str, str]:
    """Les adresses de l'OS : son domaine par nom, sous le nom vide pour un OS qui ne les nomme pas."""
    return lire_paires(reglages(os_) / "adresses")


def ecrire_adresses(os_: str, adresses: dict[str, str]) -> None:
    ecrire_paires(reglages(os_) / "adresses", adresses)


def lire_secrets(os_: str) -> dict[str, str]:
    return lire_paires(reglages(os_) / "secrets")


def ecrire_secrets(os_: str, secrets: dict[str, str]) -> None:
    """Le fichier des secrets, que seuls root et le compte de l'OS lisent."""
    ecrire_paires(reglages(os_) / "secrets", secrets, mode=0o640, groupe=compte(os_))


def port(os_: str) -> int:
    """Le port de l'OS, donné à son premier usage et gardé ensuite."""
    fichier = reglages(os_) / "port"
    if fichier.exists():
        return int(fichier.read_text())
    pris = {int(f.read_text()) for f in REGLAGES.glob("*/port")}
    libre = next(p for p in range(PREMIER_PORT, 65536) if p not in pris)
    ecrire(fichier, f"{libre}\n")
    return libre


def historique(os_: str) -> list[str]:
    """Les commits mis en service, du plus ancien au plus récent."""
    fichier = reglages(os_) / "historique"
    return fichier.read_text().split() if fichier.exists() else []


def noter_dans_l_historique(os_: str, commit: str) -> None:
    ecrire(reglages(os_) / "historique", "".join(f"{c}\n" for c in [*historique(os_), commit][-100:]))


def origines(adresses: dict[str, str]) -> str:
    """ADDRESSES : l'origine seule d'un OS qui ne nomme pas son adresse, sinon des paires nom=origine."""
    return ",".join(f"{nom}=https://{d}" if nom else f"https://{d}" for nom, d in sorted(adresses.items()))


def url_de_la_base(os_: str) -> str:
    """La base de l'OS, par le socket de la machine et sous son compte : l'adresse ne porte aucun secret."""
    nom = compte(os_)
    return f"postgresql://{nom}@{SOCKET_POSTGRES.replace('/', '%2F')}/{nom}"


def environnement(os_: str, regles: dict) -> dict[str, str]:
    """L'environnement de chaque commande de l'OS : ses secrets, puis ce que l'outil lui donne."""
    nom = compte(os_)
    env = {
        **lire_secrets(os_),
        "HOME": str(maison(os_)),
        "USER": nom,
        "LOGNAME": nom,
        "SHELL": "/bin/sh",
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "PORT": str(port(os_)),
        "ADDRESSES": origines(lire_adresses(os_)),
    }
    if regles.get("base"):
        env["DATABASE_URL"] = url_de_la_base(os_)
    return env


def par_mise(commande: str) -> list[str]:
    """Une commande d'os.toml, jouée par mise, dans le dossier d'une version, avec les outils que déclare son
    mise.toml ; mise installe ceux qui manquent, sous le compte de l'OS."""
    return ["mise", "exec", "--", "sh", "-c", commande]


def jouer_commande(os_: str, version: Path, regles: dict, cle: str) -> None:
    """Joue une commande d'os.toml sous le compte de l'OS, dans le dossier de la version ; sa sortie part à qui a
    demandé le geste. Son échec refuse le geste."""
    print(f"{cle} : {regles[cle]}", flush=True)
    nom = compte(os_)
    resultat = subprocess.run(
        ["setpriv", f"--reuid={nom}", f"--regid={nom}", "--init-groups", "--", *par_mise(regles[cle])],
        cwd=version, env=environnement(os_, regles), umask=0o022, stdin=subprocess.DEVNULL)
    if resultat.returncode != 0:
        raise Refus(f"{cle} échoue, avec le code {resultat.returncode}.")


def tous_les_os() -> list[str]:
    return sorted(d.name for d in REGLAGES.iterdir() if d.is_dir()) if REGLAGES.is_dir() else []


def recharger_caddy(os_: str, texte: str) -> None:
    """Écrit le fichier Caddy de l'OS et recharge Caddy. Si Caddy refuse, l'ancien fichier revient et Caddy garde la
    configuration qu'il servait."""
    fichier = CADDY / f"{os_}.caddy"
    avant = fichier.read_text() if fichier.exists() else None
    if texte == avant:
        return
    ecrire(fichier, texte)
    resultat = subprocess.run(["caddy", "reload", "--config", str(CADDYFILE)], capture_output=True, text=True)
    if resultat.returncode != 0:
        if avant is None:
            fichier.unlink()
        else:
            ecrire(fichier, avant)
        raise Refus(f"Caddy refuse la configuration : {resultat.stderr.strip()}")
