"""Le push : la version poussée sur main se met en service avant que la branche n'avance. Si elle ne part pas, le push
est refusé, la branche de la machine porte toujours ce qui tourne, et l'OS tourne comme avant.

Deux temps, sous deux comptes :
- recevoir, le crochet pre-receive du dépôt nu, sous le compte deploiement : il lit les branches poussées et tire de
  la version de main une archive, avec les objets que le push vient d'apporter ;
- mettre en service, en root : la version s'extrait sous le compte de l'OS, dans son propre dossier, puis les liens
  courante et servi basculent vers elle.
"""

import os
import subprocess
import sys
from pathlib import Path, PurePosixPath

from deploiement import Refus, machine, noms, os_toml

BRANCHE = "refs/heads/main"
# os.toml se lit sous le compte de l'OS, jusqu'à cette taille.
TAILLE_OS_TOML = 64 * 1024


def recevoir() -> None:
    os_ = noms.nom_os(Path.cwd().resolve().parent.name)
    branches = [ligne.split() for ligne in sys.stdin.read().splitlines()]
    for _ancien, nouveau, ref in branches:
        if not ref.startswith("refs/heads/"):
            raise Refus(f"Seules les branches se poussent : {ref} est refusé.")
        if ref == BRANCHE and set(nouveau) == {"0"}:
            raise Refus("La branche main porte ce qui tourne : elle ne s'efface pas.")
    for _ancien, nouveau, ref in branches:
        if ref == BRANCHE:
            archive = subprocess.Popen(["git", "archive", "--format=tar", nouveau], stdout=subprocess.PIPE)
            service = subprocess.run(["sudo", "-n", machine.PROGRAMME, "mettre-en-service", os_, nouveau],
                                     stdin=archive.stdout)
            archive.stdout.close()
            if archive.wait() != 0 or service.returncode != 0:
                raise Refus(f"Push refusé : l'OS {os_} tourne comme avant.")


def mettre_en_service(os_: str, commit: str) -> None:
    """Met en service la version d'un commit, que l'entrée standard porte en archive tar."""
    machine.exiger_root()
    os_ = noms.nom_os(os_)
    commit = noms.commit(commit)
    machine.exiger(os_)
    compte = machine.compte(os_)
    with machine.verrou(os_):
        version = extraire(os_, compte, commit)
        texte = machine.en_compte(compte, ["head", "-c", TAILLE_OS_TOML, "--", version / "os.toml"]).stdout \
            if (version / "os.toml").is_file() else None
        if texte is None:
            raise Refus("Le dépôt n'a pas d'os.toml à sa racine.")
        servir = os_toml.servir(os_toml.lire(texte))
        os_toml.verifier_le_dossier(version, servir)
        basculer(os_, commit, servir)
        elaguer(os_, compte, commit)
    adresses = machine.lire_adresses(os_)
    print(f"L'OS {os_} sert {commit[:7]}" + (" à " + ", ".join(f"https://{d}" for d in sorted(adresses.values()))
                                             if adresses else " ; il n'a pas encore d'adresse : <os> adresse poser"))


def extraire(os_: str, compte: str, commit: str) -> Path:
    """La version d'un commit, extraite dans son dossier sous le compte de l'OS. Une version déjà là se reprend."""
    version = machine.versions(os_) / commit
    if version.is_dir():
        # L'archive se lit jusqu'au bout : git archive, de l'autre côté, finit son envoi.
        sys.stdin.buffer.read()
        os.utime(version)
        return version
    provisoire = machine.versions(os_) / f".{commit}"
    machine.en_compte(compte, ["rm", "-rf", "--", provisoire])
    machine.en_compte(compte, ["mkdir", "--", provisoire])
    machine.en_compte(compte, ["tar", "-x", "-C", provisoire], stdin=sys.stdin.buffer)
    machine.en_compte(compte, ["mv", "-T", "--", provisoire, version])
    return version


def basculer(os_: str, commit: str, servir: PurePosixPath) -> None:
    dossier = machine.dossier(os_)
    machine.remplacer_lien(dossier / "courante", Path("versions") / commit)
    machine.remplacer_lien(dossier / "servi", Path("courante") / servir)


def elaguer(os_: str, compte: str, commit: str) -> None:
    """Garde la version en service et les plus récentes, jusqu'à VERSIONS_GARDEES."""
    autres = [v for v in machine.versions(os_).iterdir() if v.name != commit and not v.name.startswith(".")]
    autres.sort(key=lambda v: v.stat().st_mtime, reverse=True)
    for ancienne in autres[machine.VERSIONS_GARDEES - 1:]:
        machine.en_compte(compte, ["rm", "-rf", "--", ancienne])
