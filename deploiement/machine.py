"""Les places de l'outil sur la machine, et ce qu'il y fait du système : comptes, dossiers, environnement, Caddy.

Une instance est un OS en service, ou l'un de ses aperçus : l'OS d'une branche, nommé par le slug de la branche. La
même mécanique les met en service ; seules leurs places diffèrent.

  /opt/deploiement                        une copie Git de ce dépôt : le code qui tourne
  /srv/deploiement/.ssh                   les clés du compte deploiement, chacune avec sa commande forcée, que seul
                                          root écrit
  /srv/deploiement/<os>/depot.git         le dépôt nu de l'OS, au compte deploiement
  /srv/deploiement/<os>/compte            le dossier du compte de l'OS : ses outils, installés par mise, et ses caches
  /srv/deploiement/<os>/compte-apercus    celui du compte de ses aperçus
  <dossier>/versions                      les versions de l'instance, une par commit, à son compte
  <dossier>/courante                      le lien vers la version en service
  <dossier>/servi                         le lien vers le dossier qu'elle sert, pour un OS qui sert un dossier
  <dossier>/servis                        la copie à root du dossier servi de chaque version, que Caddy sert
  <dossier>/chaud                         le dossier d'un aperçu à chaud, que chaque push de sa branche met à jour
  <dossier>/donnees                       le dossier gardé d'une version à l'autre
  /etc/deploiement/<os>                   ce qui est posé pour l'OS : adresses, domaine des aperçus, secrets
  <réglages>                              le port de l'instance et l'historique de ses mises en service
  /etc/caddy/deploiement/<nom>.caddy      les adresses de l'instance dans Caddy
  deploiement-<nom>.service               le programme d'une instance qui se lance

où <dossier> est /srv/deploiement/<os> pour l'OS en service, /srv/deploiement/<os>/apercus/<aperçu> pour un aperçu ;
<réglages>, /etc/deploiement/<os> ou /etc/deploiement/<os>/apercus/<aperçu> ; <nom>, <os> ou <os>--<aperçu>.
"""

import fcntl
import os
import pwd
import shutil
import stat
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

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
# Le premier port donné à une instance ; chacune a le sien, qu'elle garde.
PREMIER_PORT = 5001
# Les versions gardées sur la machine, celle en service comprise.
VERSIONS_GARDEES = 3


@dataclass(frozen=True)
class Instance:
    os: str
    apercu: str | None = None

    @property
    def nom(self) -> str:
        return f"{self.os}--{self.apercu}" if self.apercu else self.os

    @property
    def dit(self) -> str:
        """Comment un message la nomme."""
        return f"L'aperçu {self.apercu} de l'OS {self.os}" if self.apercu else f"L'OS {self.os}"

    @property
    def compte(self) -> str:
        """Le compte Unix de l'instance, qui est aussi son rôle Postgres. Les aperçus d'un OS partagent le leur."""
        return f"ap-{self.os}" if self.apercu else f"os-{self.os}"

    @property
    def base(self) -> str:
        return f"{self.compte}.{self.apercu}" if self.apercu else self.compte

    @property
    def dossier(self) -> Path:
        return DOSSIERS / self.os / "apercus" / self.apercu if self.apercu else DOSSIERS / self.os

    @property
    def maison(self) -> Path:
        return DOSSIERS / self.os / ("compte-apercus" if self.apercu else "compte")

    @property
    def versions(self) -> Path:
        return self.dossier / "versions"

    @property
    def donnees(self) -> Path:
        return self.dossier / "donnees"

    @property
    def chaud(self) -> Path:
        return self.dossier / "chaud"

    @property
    def reglages(self) -> Path:
        return REGLAGES / self.os / "apercus" / self.apercu if self.apercu else REGLAGES / self.os

    @property
    def secrets(self) -> Path:
        """Le jeu de secrets de l'instance : celui du service, ou celui des aperçus, commun aux aperçus de l'OS."""
        return REGLAGES / self.os / ("secrets-apercus" if self.apercu else "secrets")

    @property
    def unite(self) -> str:
        return f"deploiement-{self.nom}.service"

    @property
    def fichier_caddy(self) -> Path:
        return CADDY / f"{self.nom}.caddy"


def depot(os_: str) -> Path:
    return DOSSIERS / os_ / "depot.git"


def existe(os_: str) -> bool:
    """Un OS existe dès que creer a fini : ses réglages naissent en dernier."""
    return (REGLAGES / os_).is_dir()


def ouvert(instance: Instance) -> bool:
    """Un OS existe ; un aperçu est ouvert dès que ses réglages naissent."""
    return instance.reglages.is_dir()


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


def effacer(chemin: Path) -> None:
    """Efface un dossier, ou un lien, en root : rmtree ne suit aucun lien, même posé pendant qu'il efface."""
    if chemin.is_symlink() or chemin.is_file():
        chemin.unlink()
    elif chemin.is_dir():
        shutil.rmtree(chemin)


def compte_existe(nom: str) -> bool:
    try:
        pwd.getpwnam(nom)
        return True
    except KeyError:
        return False


def preparer(instance: Instance) -> None:
    """Le compte de l'instance et ses dossiers ; chacun déjà là reste tel quel."""
    nom = instance.compte
    if not compte_existe(nom):
        jouer(["useradd", "--system", "--user-group", "--no-create-home", "--home-dir", instance.maison,
               "--shell", "/usr/sbin/nologin", nom])
    instance.dossier.mkdir(mode=0o755, parents=True, exist_ok=True)
    for chemin in (instance.maison, instance.donnees):
        if not chemin.is_dir():
            chemin.mkdir(mode=0o700)
            donner(chemin, nom)
    # Les versions sont à root, qui seul y crée et y efface un dossier ; seul le compte de l'instance y entre.
    instance.versions.mkdir(mode=0o750, exist_ok=True)
    os.chown(instance.versions, 0, pwd.getpwnam(nom).pw_gid, follow_symlinks=False)
    instance.versions.chmod(0o750)
    (instance.dossier / "servis").mkdir(mode=0o755, exist_ok=True)
    # Les réglages se lisent par les comptes de l'OS et de ses aperçus ; chaque jeu de secrets, par le sien seul.
    for reglages in (REGLAGES / instance.os, instance.reglages):
        reglages.mkdir(mode=0o755, parents=True, exist_ok=True)
        reglages.chmod(0o755)


def donner(chemin: Path, compte: str) -> None:
    """Donne un fichier ou un dossier à un compte, sans suivre de lien."""
    entree = pwd.getpwnam(compte)
    os.chown(chemin, entree.pw_uid, entree.pw_gid, follow_symlinks=False)


def copier_sans_lien(dossier: Path, chemin: str, cible: Path) -> None:
    """Copie en root, vers cible, le dossier chemin d'un dossier qu'un autre compte écrit, sans jamais suivre de lien :
    chaque nom s'ouvre depuis son dossier déjà ouvert, et un lien remplacé en route refuse la copie. Les liens se
    recopient tels quels ; un fichier spécial refuse la copie. La copie est à root."""
    sans_lien = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        fd = os.open(dossier, sans_lien | os.O_DIRECTORY)
        try:
            for nom in PurePosixPath(chemin).parts:
                suivant = os.open(nom, sans_lien | os.O_DIRECTORY, dir_fd=fd)
                os.close(fd)
                fd = suivant
            copier_le_dossier(fd, cible)
        finally:
            os.close(fd)
    except OSError as erreur:
        raise Refus(f"{chemin} ne se copie pas : {erreur.strerror}.") from None


def copier_le_dossier(fd: int, cible: Path) -> None:
    sans_lien = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    cible.mkdir(mode=0o755)
    for nom in os.listdir(fd):
        etat = os.stat(nom, dir_fd=fd, follow_symlinks=False)
        if stat.S_ISLNK(etat.st_mode):
            os.symlink(os.readlink(nom, dir_fd=fd), cible / nom)
        elif stat.S_ISDIR(etat.st_mode):
            sous = os.open(nom, sans_lien | os.O_DIRECTORY, dir_fd=fd)
            try:
                copier_le_dossier(sous, cible / nom)
            finally:
                os.close(sous)
        elif stat.S_ISREG(etat.st_mode):
            source = os.open(nom, sans_lien | os.O_NONBLOCK, dir_fd=fd)
            with open(source, "rb") as entree:
                if not stat.S_ISREG(os.fstat(entree.fileno()).st_mode):
                    raise Refus(f"{nom} n'est pas un fichier.")
                with open(os.open(cible / nom, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644), "wb") as sortie:
                    shutil.copyfileobj(entree, sortie)
        else:
            raise Refus(f"{nom} n'est ni un fichier, ni un dossier, ni un lien : il ne se sert pas.")


@contextmanager
def verrou(os_: str):
    """Un seul geste à la fois sur un OS et ses aperçus : un push, une adresse ou un secret posé s'attendent. L'OS
    existe encore une fois le verrou pris : un geste qui a attendu la fin d'un retirer s'arrête là."""
    exiger(os_)
    with open(REGLAGES / os_ / ".verrou", "w") as fichier:
        fcntl.flock(fichier, fcntl.LOCK_EX)
        exiger(os_)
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


def lire(chemin: Path) -> str | None:
    return chemin.read_text().strip() if chemin.exists() else None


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
    """Les adresses posées pour l'OS : son domaine par nom, sous le nom vide pour un OS qui ne les nomme pas."""
    return lire_paires(REGLAGES / os_ / "adresses")


def ecrire_adresses(os_: str, adresses: dict[str, str]) -> None:
    ecrire_paires(REGLAGES / os_ / "adresses", adresses)


def domaine_des_apercus(os_: str) -> str | None:
    return lire(REGLAGES / os_ / "domaine-apercus")


def adresses(instance: Instance) -> dict[str, str]:
    """Les adresses d'une instance. Celles d'un aperçu se tirent des noms des adresses de l'OS et du domaine des
    aperçus : <aperçu>.<domaine des aperçus>, ou <aperçu>.<nom>.<domaine des aperçus> pour chaque adresse nommée."""
    if not instance.apercu:
        return lire_adresses(instance.os)
    domaine = domaine_des_apercus(instance.os)
    if domaine is None:
        return {}
    noms = lire_adresses(instance.os) or {"": ""}
    return {nom: ".".join(filter(None, (instance.apercu, nom, domaine))) for nom in noms}


def lire_secrets(instance: Instance) -> dict[str, str]:
    return lire_paires(instance.secrets)


def ecrire_secrets(instance: Instance, secrets: dict[str, str]) -> None:
    """Le fichier d'un jeu de secrets, que seuls root et le compte qui s'en sert lisent."""
    ecrire_paires(instance.secrets, secrets, mode=0o640, groupe=instance.compte)


def port(instance: Instance) -> int:
    """Le port de l'instance, donné à son premier usage et gardé ensuite."""
    fichier = instance.reglages / "port"
    if fichier.exists():
        return int(fichier.read_text())
    pris = {int(f.read_text()) for f in [*REGLAGES.glob("*/port"), *REGLAGES.glob("*/apercus/*/port")]}
    libre = next(p for p in range(PREMIER_PORT, 65536) if p not in pris)
    ecrire(fichier, f"{libre}\n")
    return libre


def historique(instance: Instance) -> list[str]:
    """Les commits mis en service, du plus ancien au plus récent."""
    fichier = instance.reglages / "historique"
    return fichier.read_text().split() if fichier.exists() else []


def noter_dans_l_historique(instance: Instance, commit: str) -> None:
    ecrire(instance.reglages / "historique", "".join(f"{c}\n" for c in [*historique(instance), commit][-100:]))


def origines(adresses_: dict[str, str]) -> str:
    """ADDRESSES : l'origine seule d'un OS qui ne nomme pas son adresse, sinon des paires nom=origine."""
    return ",".join(f"{nom}=https://{d}" if nom else f"https://{d}" for nom, d in sorted(adresses_.items()))


def url_de_la_base(instance: Instance) -> str:
    """La base de l'instance, par le socket de la machine et sous son compte : l'adresse ne porte aucun secret."""
    return f"postgresql://{instance.compte}@{SOCKET_POSTGRES.replace('/', '%2F')}/{instance.base}"


def environnement(instance: Instance, regles: dict) -> dict[str, str]:
    """L'environnement de chaque commande de l'instance : son jeu de secrets, puis ce que l'outil lui donne."""
    env = {
        **lire_secrets(instance),
        "HOME": str(instance.maison),
        "USER": instance.compte,
        "LOGNAME": instance.compte,
        "SHELL": "/bin/sh",
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "PORT": str(port(instance)),
        "ADDRESSES": origines(adresses(instance)),
    }
    if regles.get("base"):
        env["DATABASE_URL"] = url_de_la_base(instance)
    return env


def par_mise(commande: str) -> list[str]:
    """Une commande d'os.toml, jouée par mise, dans le dossier d'une version, avec les outils que déclare son
    mise.toml ; mise installe ceux qui manquent, sous le compte de l'instance."""
    return ["mise", "exec", "--", "sh", "-c", commande]


def jouer_commande(instance: Instance, dossier: Path, regles: dict, cle: str) -> None:
    """Joue une commande d'os.toml sous le compte de l'instance, dans un dossier ; sa sortie part à qui a demandé le
    geste. Son échec refuse le geste."""
    print(f"{cle} : {regles[cle]}", flush=True)
    nom = instance.compte
    resultat = subprocess.run(
        ["setpriv", f"--reuid={nom}", f"--regid={nom}", "--init-groups", "--", *par_mise(regles[cle])],
        cwd=dossier, env=environnement(instance, regles), umask=0o022, stdin=subprocess.DEVNULL)
    if resultat.returncode != 0:
        raise Refus(f"{cle} échoue, avec le code {resultat.returncode}.")


def tous_les_os() -> list[str]:
    return sorted(d.name for d in REGLAGES.iterdir() if d.is_dir()) if REGLAGES.is_dir() else []


def apercus(os_: str) -> list[Instance]:
    """Les aperçus ouverts de l'OS."""
    dossier = REGLAGES / os_ / "apercus"
    return [Instance(os_, d.name) for d in sorted(dossier.iterdir()) if d.is_dir()] if dossier.is_dir() else []


def recharger_caddy(instance: Instance, texte: str | None) -> None:
    """Écrit le fichier Caddy de l'instance, ou l'efface, et recharge Caddy. Si Caddy refuse, l'ancien fichier revient
    et Caddy garde la configuration qu'il servait. Le fichier peut porter la clé d'un aperçu à chaud : seuls root et
    Caddy le lisent."""
    fichier = instance.fichier_caddy
    avant = fichier.read_text() if fichier.exists() else None
    if texte == avant:
        return
    if texte is None:
        fichier.unlink()
    else:
        ecrire(fichier, texte, mode=0o640, groupe="caddy")
    resultat = subprocess.run(["caddy", "reload", "--config", str(CADDYFILE)], capture_output=True, text=True)
    if resultat.returncode != 0:
        if avant is None:
            fichier.unlink(missing_ok=True)
        else:
            ecrire(fichier, avant, mode=0o640, groupe="caddy")
        raise Refus(f"Caddy refuse la configuration : {resultat.stderr.strip()}")
