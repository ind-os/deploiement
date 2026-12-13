"""La sauvegarde d'un OS, par restic, vers un dépôt dans un bucket S3, hors de la machine. Elle prend ce que Git ne
porte pas : la base, le dossier donnees, les deux jeux de secrets et les adresses. Elle est chiffrée par la clé de
l'OS, tirée à sa création, que sauvegarde cle montre pour le coffre de l'entreprise. Chaque nuit, un timer la joue
pour chaque OS qui a une destination et que cette machine a déjà sauvegardé une fois ; elle garde 7 jours, 4
semaines et 12 mois. Une machine qui reçoit un OS par restaurer ne sauvegarde dans son dépôt qu'après un premier
sauvegarder joué sur elle : deux machines n'y écrivent pas à la fois sans qu'on l'ait décidé.

  /etc/deploiement/<os>/cle-de-sauvegarde     la clé de l'OS, que seul root lit
  /etc/deploiement/<os>/sauvegarde            le dépôt et ses accès, que seul root lit
  /etc/deploiement/<os>/derniere-sauvegarde   l'heure de la dernière sauvegarde réussie
  /etc/deploiement/<os>/echec-de-sauvegarde   ce que dit la dernière sauvegarde, quand elle échoue
  /srv/deploiement/<os>/sauvegarde            ce qui part, le temps d'une sauvegarde : base.dump et reglages/

restaurer remet la dernière sauvegarde, ou un instantané, sur cette machine ou sur une autre : la machine qui
restaure a reçu la clé de l'OS par sauvegarde cle poser, puis le dépôt par sauvegarde poser.
"""

import getpass
import os
import secrets
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from deploiement import Refus, base, caddy, machine, mise_en_service, noms, service
from deploiement.machine import Instance

# Ce que la sauvegarde prend des réglages de l'OS.
REGLAGES_SAUVEGARDES = ("adresses", "domaine-apercus", "secrets", "secrets-apercus")
GARDER = ["--keep-daily", "7", "--keep-weekly", "4", "--keep-monthly", "12"]
CACHE = Path("/var/cache/deploiement/restic")
# Le nom de l'étape de restauration qui remplace la base.
BASE = "sa base"


def cle(os_: str) -> Path:
    return machine.REGLAGES / os_ / "cle-de-sauvegarde"


def destination(os_: str) -> Path:
    return machine.REGLAGES / os_ / "sauvegarde"


def a_envoyer(os_: str) -> Path:
    return machine.DOSSIERS / os_ / "sauvegarde"


def tirer_la_cle(os_: str) -> None:
    """La clé de l'OS, tirée une fois ; une clé déjà là reste."""
    if not cle(os_).exists():
        machine.ecrire(cle(os_), f"{secrets.token_urlsafe(32)}\n", mode=0o600)


def lire_une_valeur(invite: str) -> str:
    """Une valeur tapée masquée, ou une ligne de l'entrée standard."""
    return getpass.getpass(f"{invite} : ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\r\n")


def restic(os_: str, *arguments: str, reglages: dict[str, str] | None = None, **options) -> subprocess.CompletedProcess:
    """Joue restic sur le dépôt de l'OS, en root : il lit et écrit des fichiers, et n'exécute rien de ce qu'il porte.
    Les accès passent par l'environnement, jamais par les arguments."""
    reglages = reglages if reglages is not None else machine.lire_paires(destination(os_))
    if not reglages:
        raise Refus(f"L'OS {os_} n'a pas de destination de sauvegarde : {os_} sauvegarde poser <dépôt>")
    CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": "/root",
        "RESTIC_REPOSITORY": reglages["DEPOT"],
        "RESTIC_PASSWORD_FILE": str(cle(os_)),
        "RESTIC_CACHE_DIR": str(CACHE),
        "AWS_ACCESS_KEY_ID": reglages["AWS_ACCESS_KEY_ID"],
        "AWS_SECRET_ACCESS_KEY": reglages["AWS_SECRET_ACCESS_KEY"],
    }
    return subprocess.run(["restic", *arguments], env=env, capture_output=True, text=True, **options)


def ouvrir_le_depot(os_: str, reglages: dict[str, str]) -> bool:
    """Vérifie que la clé de l'OS ouvre le dépôt, ou le crée s'il n'existe pas. Rend vrai s'il naît."""
    lu = restic(os_, "cat", "config", reglages=reglages)
    if lu.returncode == 0:
        return False
    if "wrong password" in lu.stderr:
        raise Refus("La clé de l'OS n'ouvre pas ce dépôt. Celle qui l'a créé se pose par sauvegarde cle poser.")
    cree = restic(os_, "init", reglages=reglages)
    if cree.returncode != 0:
        raise Refus(f"Le dépôt ne s'ouvre pas et ne se crée pas :\n{lu.stderr.strip()}\n{cree.stderr.strip()}")
    return True


def poser(os_: str, depot: str) -> None:
    """Pose le dépôt de l'OS ; ses accès se tapent masqués, ou arrivent sur deux lignes de l'entrée standard."""
    depot = noms.depot_s3(depot)
    identifiant = noms.acces(lire_une_valeur("Identifiant d'accès"))
    secret = noms.acces(lire_une_valeur("Secret d'accès"))
    tirer_la_cle(os_)
    reglages = {"DEPOT": depot, "AWS_ACCESS_KEY_ID": identifiant, "AWS_SECRET_ACCESS_KEY": secret}
    neuf = ouvrir_le_depot(os_, reglages)
    machine.ecrire_paires(destination(os_), reglages, mode=0o600)
    if neuf:
        print(f"Le dépôt {depot} est créé.", flush=True)
        sauvegarder(os_)
        print(f"L'OS {os_} se sauvegarde chaque nuit.")
    elif derniere(os_):
        print(f"La clé de l'OS ouvre {depot}. L'OS {os_} se sauvegarde chaque nuit.")
    else:
        print(f"La clé de l'OS ouvre {depot}, qui porte déjà des sauvegardes. Cette machine y sauvegarde chaque nuit "
              f"après une première sauvegarde jouée sur elle : {os_} sauvegarder")


def montrer_la_cle(os_: str) -> None:
    tirer_la_cle(os_)
    print(machine.lire(cle(os_)))


def poser_la_cle(os_: str) -> None:
    """Pose la clé de l'OS, celle du coffre, pour restaurer ses sauvegardes sur cette machine."""
    valeur = noms.acces(lire_une_valeur("Clé de sauvegarde"))
    avant = machine.lire(cle(os_))
    machine.ecrire(cle(os_), f"{valeur}\n", mode=0o600)
    if destination(os_).exists():
        try:
            ouvrir_le_depot(os_, machine.lire_paires(destination(os_)))
        except Refus:
            if avant is None:
                cle(os_).unlink()
            else:
                machine.ecrire(cle(os_), f"{avant}\n", mode=0o600)
            raise
    print(f"La clé de sauvegarde de l'OS {os_} est posée.")


def lister(os_: str) -> None:
    """La destination, la dernière sauvegarde et les instantanés du dépôt."""
    reglages = machine.lire_paires(destination(os_))
    if not reglages:
        print(f"L'OS {os_} n'a pas de destination de sauvegarde : rien n'est sauvegardé.")
        return
    print(f"Destination : {reglages['DEPOT']}")
    print(dire_la_derniere(os_))
    lu = restic(os_, "snapshots", "--compact")
    if lu.returncode != 0:
        raise Refus(f"restic ne lit pas le dépôt : {lu.stderr.strip()}")
    print(lu.stdout.rstrip())


def derniere(os_: str) -> float | None:
    """L'heure de la dernière sauvegarde réussie, en secondes depuis l'époque."""
    texte = machine.lire(machine.REGLAGES / os_ / "derniere-sauvegarde")
    return float(texte) if texte else None


def dire_la_derniere(os_: str) -> str:
    quand = derniere(os_)
    echec = machine.lire(machine.REGLAGES / os_ / "echec-de-sauvegarde")
    texte = ("Dernière sauvegarde : " + datetime.fromtimestamp(quand).strftime("%d.%m.%Y %H:%M")) if quand \
        else "Aucune sauvegarde réussie depuis cette machine."
    return texte + (f" La dernière échoue : {echec}" if echec else "")


def sauvegarder(os_: str) -> None:
    """Sauvegarde l'OS ; le verrou de l'OS est pris : aucune bascule ne copie la base pendant qu'elle se lit."""
    instance = Instance(os_)
    if not destination(os_).exists():
        raise Refus(f"L'OS {os_} n'a pas de destination de sauvegarde : {os_} sauvegarde poser <dépôt>")
    dossier = a_envoyer(os_)
    machine.effacer(dossier)
    dossier.mkdir(mode=0o700)
    try:
        if base.existe(instance.base):
            with open(os.open(dossier / "base.dump", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as copie:
                lu = subprocess.run(["runuser", "-u", instance.compte, "--", "pg_dump", "-Fc", instance.base],
                                    stdout=copie, stderr=subprocess.PIPE, text=False, cwd="/")
            if lu.returncode != 0:
                raise Refus(f"pg_dump échoue : {lu.stderr.decode().strip()}")
        (dossier / "reglages").mkdir(mode=0o700)
        for nom in REGLAGES_SAUVEGARDES:
            if (instance.reglages / nom).exists():
                shutil.copy2(instance.reglages / nom, dossier / "reglages" / nom)
        chemins = [str(dossier)] + ([str(instance.donnees)] if instance.donnees.is_dir() else [])
        commit = mise_en_service.en_service(instance)
        # Un restic tué laisse son verrou dans le dépôt, qui bloque les suivants : unlock efface ceux qui sont
        # périmés, d'un processus mort de cette machine ou vieux de plus de 30 minutes, jamais un verrou vivant.
        etapes = (["unlock"],
                  ["backup", "--quiet", "--tag", (commit or "sans-version")[:12], *chemins],
                  ["forget", "--quiet", "--prune", *GARDER],
                  ["check", "--quiet"])
        for etape in etapes:
            lu = restic(os_, *etape)
            if lu.returncode != 0:
                raise Refus(f"restic {etape[0]} échoue : {lu.stderr.strip()}")
    except Refus as refus:
        machine.ecrire(machine.REGLAGES / os_ / "echec-de-sauvegarde", f"{str(refus).splitlines()[0]}\n")
        raise
    finally:
        machine.effacer(dossier)
    machine.ecrire(machine.REGLAGES / os_ / "derniere-sauvegarde", f"{time.time():.0f}\n")
    (machine.REGLAGES / os_ / "echec-de-sauvegarde").unlink(missing_ok=True)
    print(f"L'OS {os_} est sauvegardé vers {machine.lire_paires(destination(os_))['DEPOT']}.")


def sauvegarder_tout() -> None:
    """Le geste du timer de chaque nuit : chaque OS qui a une destination, l'un après l'autre. Un échec n'arrête pas
    les autres ; il se dit à la fin, et etat le montre."""
    echecs = []
    for os_ in machine.tous_les_os():
        if destination(os_).exists() and derniere(os_):
            try:
                with machine.verrou(os_):
                    sauvegarder(os_)
            except Refus as refus:
                print(refus, file=sys.stderr, flush=True)
                echecs.append(os_)
    if echecs:
        raise Refus(f"La sauvegarde échoue pour : {', '.join(echecs)}.")


def restaurer(os_: str, instantane: str) -> None:
    """Remet l'OS tel qu'un instantané le porte : sa base, son dossier donnees, ses secrets et ses adresses. Ce qui a
    été écrit depuis est perdu. La version en service repart, après avant ; sans version, un push la met en service."""
    instance = Instance(os_)
    instantane = noms.instantane(instantane)
    cible = machine.DOSSIERS / os_ / ".restauration"
    machine.effacer(cible)
    cible.mkdir(mode=0o700)
    try:
        # restore prend un verrou partagé, que bloque un verrou exclusif : celui d'une machine morte en pleine
        # sauvegarde, justement quand on restaure ailleurs. unlock efface ceux qui sont périmés, jamais un verrou vivant.
        for etape in (["unlock"], ["restore", instantane, "--target", str(cible)]):
            lu = restic(os_, *etape)
            if lu.returncode != 0:
                raise Refus(f"restic {etape[0]} échoue : {lu.stderr.strip()}")
        # L'instantané porte les chemins de la machine qui l'a pris, les mêmes pour un même OS.
        source = cible / str(a_envoyer(os_)).lstrip("/")
        donnees = cible / str(instance.donnees).lstrip("/")
        if not source.is_dir():
            raise Refus(f"L'instantané {instantane} ne porte pas de sauvegarde de l'OS {os_}.")
        print(f"Restauration de l'OS {os_}, instantané {instantane}.", flush=True)
        verifier_les_adresses(os_, source / "reglages")
        # La base se remplit à côté, l'OS tournant encore : une copie illisible le laisse tel qu'il était.
        restauree = (source / "base.dump").exists() and lire_la_base(instance, source / "base.dump")
        etapes = ([(BASE, lambda: base.remplacer(instance, restauree))] if restauree else []) \
            + ([("son dossier donnees", lambda: remettre_les_donnees(instance, donnees))] if donnees.is_dir() else []) \
            + [("ses secrets et ses adresses", lambda: remettre_les_reglages(os_, source / "reglages"))]
        remettre(instance, etapes, "La restauration")
    finally:
        machine.effacer(cible)
    commit = mise_en_service.en_service(instance)
    if commit:
        mise_en_service.activer(instance, commit, mise_en_service.lire_regles(instance, instance.versions / commit),
                                avant=True)
    else:
        caddy.appliquer(instance)
    for apercu in machine.apercus(os_):
        caddy.appliquer(apercu)
        if service.actif(apercu):
            service.demarrer(apercu)
    print(f"L'OS {os_} est restauré : sa base, son dossier donnees, ses secrets et ses adresses.")
    if not commit:
        print(f"Il n'a pas de version en service : git push deploiement@<machine>:{os_} main")


def remettre(instance: Instance, etapes: list, geste: str) -> None:
    """Arrête l'OS et joue chaque étape, nommée par ce qu'elle remet. Si l'une échoue, la version en service repart,
    sans retour en arrière : une base déjà remplacée le reste. Le refus dit ce qui est remis et ce qui ne l'est pas."""
    faites, interrompue = [], None
    try:
        service.arreter(instance)
        for nom, etape in etapes:
            interrompue = nom
            etape()
            faites.append(nom)
            interrompue = None
    except Refus as refus:
        touchees = faites + [interrompue]
        restantes = [nom for nom, _ in etapes if nom not in touchees]
        try:
            reparti = repartir(instance, avant=BASE in touchees)
        except Refus as arrete:
            reparti = str(arrete)
        bilan = [f"{geste} de l'OS {instance.os} s'arrête : {refus}",
                 f"Remis : {', '.join(faites)}." if faites else "Rien n'est remis.",
                 f"Interrompu en route : {interrompue}." if interrompue else "",
                 f"Pas remis : {', '.join(restantes)}." if restantes else "",
                 reparti]
        raise Refus("\n".join(ligne for ligne in bilan if ligne)) from None


def repartir(instance: Instance, avant: bool) -> str:
    """Redémarre la version en service ; avant se joue sur une base qu'un geste a touchée. Rend ce qui s'est passé ; une
    version qui ne repart pas se refuse, en disant comment la relancer."""
    commit = mise_en_service.en_service(instance)
    if not commit:
        return f"{instance.dit} n'a pas de version en service : git push deploiement@<machine>:{instance.os} main"
    try:
        mise_en_service.activer(instance, commit, mise_en_service.lire_regles(instance, instance.versions / commit),
                                avant=avant)
    except Refus as refus:
        raise Refus(f"{instance.dit} est arrêté : {commit[:7]} ne repart pas : {refus}\n"
                    f"Il se relance par : ssh deploiement@<machine> {instance.os} relancer") from None
    return f"{instance.dit} tourne à nouveau, sur {commit[:7]}."


def remettre_les_donnees(instance: Instance, donnees: Path) -> None:
    instance.donnees.mkdir(mode=0o700, exist_ok=True)
    machine.jouer(["rsync", "-a", "--delete", f"{donnees}/", f"{instance.donnees}/"])
    machine.jouer(["chown", "-R", "-h", f"{instance.compte}:{instance.compte}", instance.donnees])


def verifier_les_adresses(os_: str, reglages: Path) -> None:
    """Une adresse restaurée n'appartient à aucun autre OS de la machine."""
    for domaine in machine.lire_paires(reglages / "adresses").values():
        for autre in machine.tous_les_os():
            if autre != os_ and domaine in machine.lire_adresses(autre).values():
                raise Refus(f"{domaine} est déjà une adresse de l'OS {autre} sur cette machine.")


def lire_la_base(instance: Instance, copie: Path) -> str:
    """Remplit de sa copie une base neuve, à côté de celle de l'instance et à son compte. pg_restore se joue sous ce
    compte : ce que la copie fait jouer à Postgres tourne avec ses droits, jamais en superutilisateur. Rend son nom."""
    print("Lecture de la copie de la base.", flush=True)
    nom = f"{instance.base}.restauration"
    base.sql(f'drop database if exists "{nom}" with (force)')
    base.creer(instance, nom)
    with open(copie, "rb") as entree:
        lu = subprocess.run(["runuser", "-u", instance.compte, "--", "pg_restore", "--no-owner", "--no-acl",
                             "--exit-on-error", "-d", nom],
                            stdin=entree, capture_output=True, cwd="/")
    if lu.returncode != 0:
        base.sql(f'drop database "{nom}" with (force)')
        erreur = lu.stderr.decode().strip()
        if "unsupported version" in erreur:
            version = machine.jouer(["pg_lsclusters", "-h"]).stdout.split()[0]
            raise Refus(f"La copie de la base vient d'un Postgres plus récent que celui de la machine, {version} : "
                        "elle se restaure sur une machine qui a le même Postgres, ou un plus récent.")
        raise Refus(f"pg_restore échoue : {erreur}")
    return nom


def remettre_les_reglages(os_: str, reglages: Path) -> None:
    """Les deux jeux de secrets, chacun lisible par son seul compte, les adresses et le domaine des aperçus."""
    for jeu in (Instance(os_), Instance(os_, "-")):
        fichier = reglages / jeu.secrets.name
        if fichier.exists():
            if not machine.compte_existe(jeu.compte):
                machine.jouer(["useradd", "--system", "--user-group", "--no-create-home", "--home-dir", jeu.maison,
                               "--shell", "/usr/sbin/nologin", jeu.compte])
            machine.ecrire_secrets(jeu, machine.lire_paires(fichier))
    if (reglages / "adresses").exists():
        machine.ecrire_adresses(os_, machine.lire_paires(reglages / "adresses"))
    if (reglages / "domaine-apercus").exists():
        machine.ecrire(machine.REGLAGES / os_ / "domaine-apercus", (reglages / "domaine-apercus").read_text())


def jouer(os_: str, mots: list[str]) -> None:
    match mots:
        case [] | ["lister"]:
            lister(os_)
        case ["poser", depot]:
            poser(os_, depot)
        case ["cle"]:
            montrer_la_cle(os_)
        case ["cle", "poser"]:
            poser_la_cle(os_)
        case _:
            raise Refus(f"Usage : ssh deploiement@<machine> {os_} sauvegarde [lister] | poser <dépôt> | cle [poser]")
