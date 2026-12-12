"""La mise en service d'une version, et le retour à la précédente.

Un push sur main se met en service avant que la branche n'avance :
1. la version se construit à côté, dans son propre dossier, par construire ; l'ancienne continue de servir ;
2. la bascule : arrêt de l'ancienne, copie de la base, avant, démarrage de la nouvelle, vérification qu'elle écoute ;
3. si une étape échoue, la base d'avant revient, l'ancienne version repart et le push est refusé : la branche de la
   machine porte toujours ce qui tourne.

Deux temps, sous deux comptes : recevoir, le crochet pre-receive du dépôt nu, sous le compte deploiement, tire de la
version de main une archive, avec les objets que le push vient d'apporter ; mettre en service, en root, l'extrait et la
construit sous le compte de l'OS, puis bascule.
"""

import os
import subprocess
import sys
from pathlib import Path

from deploiement import Refus, base, caddy, machine, noms, os_toml, service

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
            service_ = subprocess.run(["sudo", "-n", machine.PROGRAMME, "mettre-en-service", os_, nouveau],
                                      stdin=archive.stdout)
            archive.stdout.close()
            if archive.wait() != 0 or service_.returncode != 0:
                raise Refus("Push refusé.")


def en_service(os_: str) -> str | None:
    """Le commit de la version en service, s'il y en a une."""
    lien = machine.dossier(os_) / "courante"
    return Path(os.readlink(lien)).name if lien.is_symlink() else None


def lire_regles(os_: str, version: Path) -> dict:
    """os.toml, lu sous le compte de l'OS : un lien vers un fichier de la machine ne se lit pas en root."""
    if not (version / "os.toml").is_file():
        raise Refus("Le dépôt n'a pas d'os.toml à sa racine.")
    texte = machine.en_compte(machine.compte(os_), ["head", "-c", TAILLE_OS_TOML, "--", version / "os.toml"]).stdout
    return os_toml.lire(texte)


def mettre_en_service(os_: str, commit: str) -> None:
    """Met en service la version d'un commit, que l'entrée standard porte en archive tar."""
    machine.exiger_root()
    os_ = noms.nom_os(os_)
    commit = noms.commit(commit)
    machine.exiger(os_)
    with machine.verrou(os_):
        machine.preparer_les_dossiers(os_)
        version, neuve = extraire(os_, commit)
        try:
            regles = lire_regles(os_, version)
            if neuve:
                preparer(os_, version, regles)
                if "construire" in regles:
                    machine.jouer_commande(os_, version, regles, "construire")
            basculer(os_, commit, regles)
        except Refus:
            # Une version refusée ne garde pas sa place sur le disque, sauf celle qui sert encore.
            if neuve and en_service(os_) != commit:
                machine.en_compte(machine.compte(os_), ["rm", "-rf", "--", version])
            raise
        machine.noter_dans_l_historique(os_, commit)
        elaguer(os_)
    adresses = machine.lire_adresses(os_)
    print(f"L'OS {os_} sert {commit[:7]}" + (" à " + ", ".join(f"https://{d}" for d in sorted(adresses.values()))
                                             if adresses else " ; il n'a pas encore d'adresse : <os> adresse poser"))


def extraire(os_: str, commit: str) -> tuple[Path, bool]:
    """La version d'un commit, extraite dans son dossier sous le compte de l'OS. Une version déjà mise en service se
    reprend telle quelle ; une autre s'extrait à neuf. Rend son dossier, et s'il est neuf."""
    compte = machine.compte(os_)
    version = machine.versions(os_) / commit
    if version.is_dir() and commit in machine.historique(os_):
        # L'archive se lit jusqu'au bout : git archive, de l'autre côté, finit son envoi.
        sys.stdin.buffer.read()
        return version, False
    provisoire = machine.versions(os_) / f".{commit}"
    machine.en_compte(compte, ["rm", "-rf", "--", provisoire, version])
    machine.en_compte(compte, ["mkdir", "--", provisoire])
    machine.en_compte(compte, ["tar", "-x", "-C", provisoire], stdin=sys.stdin.buffer)
    machine.en_compte(compte, ["mv", "-T", "--", provisoire, version])
    return version, True


def preparer(os_: str, version: Path, regles: dict) -> None:
    """Vérifie le dossier servi, et relie le dossier donnees de la version à celui de l'OS."""
    if "servir" in regles:
        os_toml.verifier_le_dossier(version, regles["servir"])
    if "donnees" in regles:
        lien = version / regles["donnees"]
        if lien.is_symlink() or lien.exists():
            raise Refus(f"os.toml : donnees nomme {regles['donnees']}, que le dépôt porte déjà.")
        compte = machine.compte(os_)
        machine.en_compte(compte, ["mkdir", "-p", "--", lien.parent])
        machine.en_compte(compte, ["ln", "-s", "--", machine.donnees(os_), lien])


def activer(os_: str, commit: str, regles: dict, avant: bool) -> None:
    """Met en service une version construite, la base prête : avant, si demandé, puis lancer ou le dossier servi."""
    dossier = machine.dossier(os_)
    machine.remplacer_lien(dossier / "courante", Path("versions") / commit)
    if "servir" in regles:
        machine.remplacer_lien(dossier / "servi", Path("courante") / regles["servir"])
    else:
        (dossier / "servi").unlink(missing_ok=True)
    if avant and "avant" in regles:
        machine.jouer_commande(os_, machine.versions(os_) / commit, regles, "avant")
    if "lancer" in regles:
        service.demarrer(os_)
    else:
        service.retirer(os_)
    caddy.appliquer(os_)


def desactiver(os_: str) -> None:
    """Aucune version en service."""
    service.arreter(os_)
    for lien in ("courante", "servi"):
        (machine.dossier(os_) / lien).unlink(missing_ok=True)
    caddy.appliquer(os_)


def basculer(os_: str, commit: str, regles: dict) -> None:
    ancienne = en_service(os_)
    service.arreter(os_)
    copie = False
    if regles.get("base"):
        existait = base.existe(machine.compte(os_))
        base.creer(os_)
        if ancienne and existait:
            print("Copie de la base.", flush=True)
            base.copier(os_, ancienne)
            copie = True
    try:
        activer(os_, commit, regles, avant=True)
    except Refus as refus:
        print(refus, file=sys.stderr, flush=True)
        service.arreter(os_)
        if copie:
            base.remettre(os_, ancienne)
        if ancienne:
            activer(os_, ancienne, lire_regles(os_, machine.versions(os_) / ancienne), avant=False)
            raise Refus(f"L'OS {os_} tourne comme avant, sur {ancienne[:7]}" + (", avec sa base d'avant." if copie else "."))
        desactiver(os_)
        raise Refus(f"L'OS {os_} n'a aucune version en service.")


def revenir(os_: str, avec_la_base: bool) -> None:
    """Remet la version précédente, sans la reconstruire ; avec la base, celle que sa copie a gardée."""
    with machine.verrou(os_):
        courante = en_service(os_)
        cible = next((c for c in reversed(machine.historique(os_))
                      if c != courante and (machine.versions(os_) / c).is_dir()), None)
        if cible is None:
            raise Refus(f"L'OS {os_} n'a pas de version précédente sur la machine.")
        regles = lire_regles(os_, machine.versions(os_) / cible)
        if avec_la_base and not (regles.get("base") and base.existe(base.nom_de_copie(os_, cible))):
            raise Refus(f"La base de {cible[:7]} n'a pas de copie sur la machine.")
        service.arreter(os_)
        if avec_la_base:
            base.remettre(os_, cible)
        try:
            activer(os_, cible, regles, avant=False)
        except Refus:
            if courante:
                activer(os_, courante, lire_regles(os_, machine.versions(os_) / courante), avant=False)
            raise
        machine.noter_dans_l_historique(os_, cible)
        # La branche de la machine porte ce qui tourne.
        machine.en_compte(machine.COMPTE, ["git", "-C", machine.depot(os_), "update-ref", BRANCHE, cible])
    print(f"L'OS {os_} sert {cible[:7]}" + (", avec la base de sa copie." if avec_la_base else "."))


def elaguer(os_: str) -> None:
    """Garde les versions des derniers commits mis en service, jusqu'à VERSIONS_GARDEES, et les copies de leur base."""
    gardees = []
    for commit in reversed(machine.historique(os_)):
        if commit not in gardees and len(gardees) < machine.VERSIONS_GARDEES:
            gardees.append(commit)
    for version in machine.versions(os_).iterdir():
        if version.name not in gardees:
            machine.en_compte(machine.compte(os_), ["rm", "-rf", "--", version])
    if base.existe(machine.compte(os_)):
        base.elaguer_les_copies(os_, set(gardees))
