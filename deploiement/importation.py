"""L'import de la base ou du dossier donnees d'un OS, d'une copie que porte l'entrée standard :

  pg_dump -Fc <base> | ssh deploiement@<machine> <os> importer base
  tar -C <dossier> -c . | ssh deploiement@<machine> <os> importer donnees

Chaque import se joue comme restaurer : la copie se lit à côté, l'OS tournant encore, et une copie illisible le laisse
tel qu'il était ; puis l'OS s'arrête, sa base ou son dossier donnees est remplacé, et la version en service repart,
après avant pour une base. Un OS sans version reçoit ses imports avant son premier push, qui les retrouve : sa base naît
de l'import, et son dossier donnees existe dès creer.

  /srv/deploiement/<os>/.importation          la copie de la base, le temps de la lire, que seul root lit
  /srv/deploiement/<os>/.donnees-importees    l'archive ouverte, au compte de l'OS, le temps de la vérifier
  /srv/deploiement/<os>/.donnees-remplacees   l'ancien dossier donnees, le temps du remplacement
"""

import contextlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from deploiement import Refus, base, machine, mise_en_service, sauvegardes
from deploiement.machine import Instance

# La commande qui met sur l'entrée standard ce que chaque import lit.
COMMANDES = {
    "base": "pg_dump -Fc <base> | ssh deploiement@<machine> {os} importer base",
    "donnees": "tar -C <dossier> -c . | ssh deploiement@<machine> {os} importer donnees",
}
BLOC = 64 * 1024
DONNEES = "son dossier donnees"


def importer(os_: str, mots: list[str]) -> None:
    match mots:
        case ["base"]:
            importer_la_base(os_)
        case ["donnees"]:
            importer_les_donnees(os_)
        case _:
            raise Refus("Usage :\n" + "\n".join(f"  {commande.format(os=os_)}" for commande in COMMANDES.values()))


def lire_le_debut(os_: str, quoi: str) -> bytes:
    """Le premier bloc de l'entrée standard : un terminal ou une entrée vide refusent l'import, qui dit sa commande."""
    commande = COMMANDES[quoi].format(os=os_)
    if sys.stdin.isatty():
        raise Refus(f"importer {quoi} lit sa copie sur l'entrée standard : {commande}")
    debut = sys.stdin.buffer.read(BLOC)
    if not debut:
        raise Refus(f"L'entrée standard est vide. importer {quoi} y lit sa copie : {commande}")
    return debut


def exiger_la_cle(instance: Instance, cle: str) -> None:
    """La version en service, s'il y en a une, dit dans os.toml la clé qui donne un sens à l'import."""
    commit = mise_en_service.en_service(instance)
    if commit and cle not in mise_en_service.lire_regles(instance, instance.versions / commit):
        raise Refus(f"L'os.toml de la version en service ne dit pas {cle} : rien ne lirait ce qui s'importe.")


def repartir(instance: Instance, avant: bool, fait: str) -> None:
    """La version en service repart, une fois l'import fait ; si elle ne repart pas, le refus dit que l'import est
    fait."""
    try:
        print(sauvegardes.repartir(instance, avant=avant))
    except Refus as refus:
        raise Refus(f"{fait}\n{refus}") from None
    print(fait)


def importer_la_base(os_: str) -> None:
    """Remplit de la copie une base à côté, l'OS tournant encore ; puis, l'OS arrêté, en fait sa base et joue avant.
    La copie vient d'ailleurs : pg_restore la lit sous le compte de l'OS, sans propriétaires ni droits."""
    instance = Instance(os_)
    exiger_la_cle(instance, "base")
    debut = lire_le_debut(os_, "base")
    dossier = machine.DOSSIERS / os_ / ".importation"
    machine.effacer(dossier)
    dossier.mkdir(mode=0o700)
    try:
        copie = dossier / "base.dump"
        with open(os.open(copie, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as sortie:
            sortie.write(debut)
            shutil.copyfileobj(sys.stdin.buffer, sortie)
        importee = sauvegardes.lire_la_base(instance, copie)
    finally:
        machine.effacer(dossier)
    sauvegardes.remettre(instance, [(sauvegardes.BASE, lambda: base.remplacer(instance, importee))],
                         "L'import de la base")
    repartir(instance, avant=True, fait=f"La base de l'OS {os_} est importée.")


def importer_les_donnees(os_: str) -> None:
    """Ouvre l'archive à côté, sous le compte de l'OS, et la vérifie ; puis, l'OS arrêté, en fait son dossier donnees."""
    instance = Instance(os_)
    exiger_la_cle(instance, "donnees")
    debut = lire_le_debut(os_, "donnees")
    neuves = instance.dossier / ".donnees-importees"
    ancien = instance.dossier / ".donnees-remplacees"
    machine.effacer(neuves)
    neuves.mkdir(mode=0o700)
    machine.donner(neuves, instance.compte)
    try:
        ouvrir_l_archive(instance, debut, neuves)
        verifier_le_dossier(neuves)
        sauvegardes.remettre(instance, [(DONNEES, lambda: remplacer_les_donnees(instance, neuves, ancien))],
                             "L'import du dossier donnees")
        repartir(instance, avant=False, fait=f"Le dossier donnees de l'OS {os_} est importé.")
    finally:
        machine.effacer(neuves)
        machine.effacer(ancien)


def ouvrir_l_archive(instance: Instance, debut: bytes, dossier: Path) -> None:
    """Ouvre l'archive dans le dossier, sous le compte de l'OS, jamais en root. tar y ôte le / de tête des noms, refuse
    un nom qui porte .., n'écrit rien à travers un lien qu'elle pose, et ne rend ni propriétaire ni bit setuid."""
    nom = instance.compte
    commande = ["setpriv", f"--reuid={nom}", f"--regid={nom}", "--init-groups", "--",
                "tar", "-x", "--no-same-owner", "--no-same-permissions", "-f", "-", "-C", str(dossier)]
    with tempfile.TemporaryFile() as dit:
        tar = subprocess.Popen(commande, stdin=subprocess.PIPE, stdout=dit, stderr=dit, cwd="/", umask=0o077,
                               env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
        # tar qui s'arrête en route ferme son entrée : la suite de l'archive ne se lit pas.
        with contextlib.suppress(BrokenPipeError):
            tar.stdin.write(debut)
            shutil.copyfileobj(sys.stdin.buffer, tar.stdin)
        with contextlib.suppress(BrokenPipeError):
            tar.stdin.close()
        code = tar.wait()
        dit.seek(0)
        texte = dit.read().decode(errors="replace").strip()
    if code != 0:
        raise Refus(f"L'archive ne s'ouvre pas : {texte}")
    if texte:
        print(texte, flush=True)


def verifier_le_dossier(dossier: Path) -> None:
    """Ce que l'archive a posé, lu en root sans suivre aucun lien : des fichiers et des dossiers, sans bit setuid ni
    setgid, et des liens qui restent dans le dossier. Autre chose refuse l'archive."""
    racine = dossier.resolve()
    for parent, dossiers, fichiers in dossier.walk():
        for nom in dossiers + fichiers:
            element = parent / nom
            mode = element.lstat().st_mode
            chemin = element.relative_to(dossier)
            if stat.S_ISLNK(mode):
                try:
                    dedans = element.resolve().is_relative_to(racine)
                except (OSError, RuntimeError):
                    dedans = False
                if not dedans:
                    raise Refus(f"Le lien {chemin} de l'archive mène hors du dossier : l'archive est refusée.")
            elif not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                raise Refus(f"{chemin} n'est ni un fichier, ni un dossier, ni un lien : l'archive est refusée.")
            elif mode & (stat.S_ISUID | stat.S_ISGID):
                raise Refus(f"{chemin} porte un bit setuid ou setgid : l'archive est refusée.")


def remplacer_les_donnees(instance: Instance, neuves: Path, ancien: Path) -> None:
    """Le dossier importé prend la place du dossier donnees, au compte de l'OS et fermé aux autres comptes. L'ancien
    reste à côté jusqu'à la fin du geste ; si le remplacement échoue, il reste en place."""
    machine.effacer(ancien)
    try:
        if instance.donnees.is_dir():
            instance.donnees.rename(ancien)
        try:
            neuves.rename(instance.donnees)
        except OSError:
            if ancien.is_dir():
                ancien.rename(instance.donnees)
            raise
    except OSError as erreur:
        raise Refus(f"Le dossier donnees ne se remplace pas : {erreur.strerror}.") from None
    instance.donnees.chmod(0o700)
