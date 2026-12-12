"""La mise en service d'une version, et le retour à la précédente, pour un OS comme pour un aperçu.

Un push sur main, ou sur la branche d'un aperçu ouvert, se met en service avant que la branche n'avance :
1. la version se construit à côté, dans son propre dossier, par construire ; l'ancienne continue de servir ;
2. la bascule : arrêt de l'ancienne, copie de la base, avant, démarrage de la nouvelle, vérification qu'elle écoute ;
3. si une étape échoue, la base d'avant revient, l'ancienne version repart et le push est refusé : la branche de la
   machine porte toujours ce qui tourne.

Un aperçu à chaud reçoit le push de sa branche une fois la branche avancée, sur place : apercus.suivre. Une branche
effacée ferme son aperçu.

Deux temps, sous deux comptes : les crochets du dépôt nu, sous le compte deploiement, tirent de chaque version une
archive, avec les objets que le push vient d'apporter ; root l'extrait et la construit sous le compte de l'instance,
puis bascule.
"""

import contextlib
import os
import subprocess
import sys
from pathlib import Path

from deploiement import Refus, base, caddy, machine, noms, os_toml, service
from deploiement.machine import Instance

BRANCHE = "refs/heads/main"
# os.toml se lit sous le compte de l'instance, jusqu'à cette taille.
TAILLE_OS_TOML = 64 * 1024


def lire_les_branches() -> tuple[str, list[tuple[str, str, str]]]:
    """Dans un crochet : l'OS du dépôt, et chaque branche poussée, avec son nom, son commit et s'il est effacé."""
    os_ = noms.nom_os(Path.cwd().resolve().parent.name)
    branches = []
    for ligne in sys.stdin.read().splitlines():
        _ancien, nouveau, ref = ligne.split()
        if not ref.startswith("refs/heads/"):
            raise Refus(f"Seules les branches se poussent : {ref} est refusé.")
        branches.append((ref.removeprefix("refs/heads/"), nouveau, set(nouveau) == {"0"}))
    return os_, branches


def apercu_de(os_: str, branche: str) -> Instance | None:
    """L'aperçu ouvert de cette branche, s'il y en a un."""
    try:
        instance = Instance(os_, noms.slug(branche))
    except Refus:
        return None
    if machine.ouvert(instance) and machine.lire(instance.reglages / "branche") == branche:
        return instance
    return None


def envoyer(commit: str, commande: list[str]) -> bool:
    """Envoie l'archive d'un commit à une sous-commande jouée en root."""
    archive = subprocess.Popen(["git", "archive", "--format=tar", commit], stdout=subprocess.PIPE)
    resultat = subprocess.run(["sudo", "-n", machine.PROGRAMME, *commande], stdin=archive.stdout)
    archive.stdout.close()
    return archive.wait() == 0 and resultat.returncode == 0


def recevoir() -> None:
    """Le crochet pre-receive : main, et la branche d'un aperçu construit, se mettent en service avant d'avancer."""
    os_, branches = lire_les_branches()
    if any(nom == "main" and efface for nom, _, efface in branches):
        raise Refus("La branche main porte ce qui tourne : elle ne s'efface pas.")
    # main se met en service en dernier : l'aperçu d'une autre branche qui échoue la laisse telle qu'elle tournait.
    for nom, commit, efface in sorted(branches, key=lambda branche: branche[0] == "main"):
        apercu = None if nom == "main" or efface else apercu_de(os_, nom)
        if apercu and (apercu.reglages / "a-chaud").exists():
            continue
        if nom == "main" or apercu:
            if not envoyer(commit, ["mettre-en-service", os_, commit, *([apercu.apercu] if apercu else [])]):
                raise Refus("Push refusé.")


def recu() -> None:
    """Le crochet post-receive : un aperçu à chaud suit sa branche sur place, et une branche effacée ferme son aperçu."""
    os_, branches = lire_les_branches()
    for nom, commit, efface in branches:
        apercu = None if nom == "main" else apercu_de(os_, nom)
        if apercu is None:
            continue
        if efface:
            subprocess.run(["sudo", "-n", machine.PROGRAMME, "geste", "livrer", os_, f"{os_} apercu fermer {nom}"])
        elif (apercu.reglages / "a-chaud").exists():
            envoyer(commit, ["suivre", os_, apercu.apercu, commit])


def en_service(instance: Instance) -> str | None:
    """Le commit de la version en service, s'il y en a une."""
    lien = instance.dossier / "courante"
    return Path(os.readlink(lien)).name if lien.is_symlink() else None


def lire_regles(instance: Instance, dossier: Path) -> dict:
    """os.toml, lu sous le compte de l'instance : un lien vers un fichier de la machine ne se lit pas en root."""
    if not (dossier / "os.toml").is_file():
        raise Refus("Le dépôt n'a pas d'os.toml à sa racine.")
    texte = machine.en_compte(instance.compte, ["head", "-c", TAILLE_OS_TOML, "--", dossier / "os.toml"]).stdout
    return os_toml.lire(texte)


def mettre_en_service(instance: Instance, commit: str, archive) -> None:
    """Met en service la version d'un commit, que porte l'archive tar ; le verrou de l'OS est pris."""
    machine.preparer(instance)
    version, neuve = extraire(instance, commit, archive)
    try:
        regles = lire_regles(instance, version)
        if neuve:
            preparer_la_version(instance, version, regles)
            if "construire" in regles:
                machine.jouer_commande(instance, version, regles, "construire")
        basculer(instance, commit, regles)
    except Refus:
        # Une version refusée ne garde pas sa place sur le disque, sauf celle qui sert encore.
        if neuve and en_service(instance) != commit:
            machine.effacer(version)
        raise
    machine.noter_dans_l_historique(instance, commit)
    elaguer(instance)
    print(f"{instance.dit} sert {commit[:7]}{dire_les_adresses(instance)}")


def dire_les_adresses(instance: Instance) -> str:
    adresses = machine.adresses(instance)
    if not adresses:
        return " ; il n'a pas encore d'adresse."
    cle = caddy.cle_a_chaud(instance)
    return " à " + ", ".join(f"https://{d}/" + (f"?cle={cle}" if cle else "") for d in sorted(adresses.values()))


def extraire(instance: Instance, commit: str, archive) -> tuple[Path, bool]:
    """La version d'un commit, extraite dans son dossier sous le compte de l'instance. Une version déjà mise en service
    se reprend telle quelle ; une autre s'extrait à neuf. Rend son dossier, et s'il est neuf."""
    version = instance.versions / commit
    if version.is_dir() and commit in machine.historique(instance):
        # L'archive se lit jusqu'au bout : git archive, de l'autre côté, finit son envoi.
        archive.read()
        return version, False
    extraire_dans(instance, archive, version)
    return version, True


def extraire_dans(instance: Instance, archive, dossier: Path) -> None:
    """Extrait une archive dans un dossier neuf, sous le compte de l'instance."""
    provisoire = dossier.with_name(f".{dossier.name}")
    machine.effacer(provisoire)
    machine.effacer(dossier)
    provisoire.mkdir(mode=0o755)
    machine.donner(provisoire, instance.compte)
    machine.en_compte(instance.compte, ["tar", "-x", "-C", provisoire], stdin=archive)
    provisoire.rename(dossier)


def preparer_la_version(instance: Instance, dossier: Path, regles: dict) -> None:
    """Relie le dossier donnees de la version à celui de l'instance."""
    if "donnees" in regles:
        lien = dossier / regles["donnees"]
        if lien.is_symlink() or lien.exists():
            raise Refus(f"os.toml : donnees nomme {regles['donnees']}, que le dépôt porte déjà.")
        machine.en_compte(instance.compte, ["mkdir", "-p", "--", lien.parent])
        machine.en_compte(instance.compte, ["ln", "-s", "--", instance.donnees, lien])


def activer(instance: Instance, commit: str, regles: dict, avant: bool) -> None:
    """Met en service une version construite, la base prête : avant, si demandé, puis lancer ou le dossier servi."""
    (instance.reglages / "a-chaud").unlink(missing_ok=True)
    if "servir" in regles:
        copier_le_dossier_servi(instance, commit, regles)
    machine.remplacer_lien(instance.dossier / "courante", Path("versions") / commit)
    if "servir" in regles:
        machine.remplacer_lien(instance.dossier / "servi", Path("servis") / commit)
    else:
        (instance.dossier / "servi").unlink(missing_ok=True)
    if avant and "avant" in regles:
        machine.jouer_commande(instance, instance.versions / commit, regles, "avant")
    if "lancer" in regles:
        service.demarrer(instance)
    else:
        service.retirer(instance)
    caddy.appliquer(instance)


def copier_le_dossier_servi(instance: Instance, commit: str, regles: dict) -> None:
    """Le dossier que sert une version, tel que construire l'a laissé, copié par root : le compte de l'instance, qui
    écrit dans ses versions, n'écrit pas ce que Caddy sert. Un lien de la copie qui en sort la refuse."""
    copie = instance.dossier / "servis" / commit
    if copie.is_dir():
        return
    provisoire = copie.with_name(f".{commit}")
    machine.effacer(provisoire)
    try:
        machine.copier_sans_lien(instance.versions / commit, str(regles["servir"]), provisoire)
        os_toml.verifier_le_dossier(provisoire)
    except Refus:
        machine.effacer(provisoire)
        raise
    provisoire.rename(copie)


def desactiver(instance: Instance) -> None:
    """Aucune version en service."""
    service.arreter(instance)
    for lien in ("courante", "servi"):
        (instance.dossier / lien).unlink(missing_ok=True)
    caddy.appliquer(instance)


def preparer_la_base(instance: Instance, regles: dict, dossier: Path) -> bool:
    """Crée la base qui manque ; celle d'un aperçu naît remplie par demo. Rend vrai si la base naît."""
    if not regles.get("base"):
        return False
    neuve = base.creer(instance)
    if neuve and instance.apercu and "demo" in regles:
        machine.jouer_commande(instance, dossier, regles, "demo")
    return neuve


def basculer(instance: Instance, commit: str, regles: dict) -> None:
    ancienne = en_service(instance)
    copie = neuve = False
    try:
        service.arreter(instance)
        if regles.get("base") and ancienne and base.existe(instance.base):
            print("Copie de la base.", flush=True)
            base.copier(instance, ancienne)
            copie = True
        neuve = preparer_la_base(instance, regles, instance.versions / commit)
        activer(instance, commit, regles, avant=True)
    except Refus as refus:
        print(refus, file=sys.stderr, flush=True)
        # Le retour en arrière va au bout, même si l'arrêt échoue à nouveau.
        with contextlib.suppress(Refus):
            service.arreter(instance)
        if neuve:
            base.effacer(instance)
        if copie:
            base.remettre(instance, ancienne)
        if ancienne:
            activer(instance, ancienne, lire_regles(instance, instance.versions / ancienne), avant=False)
            raise Refus(f"{instance.dit} tourne comme avant, sur {ancienne[:7]}"
                        + (", avec sa base d'avant." if copie else ".")) from None
        desactiver(instance)
        raise Refus(f"{instance.dit} n'a aucune version en service.") from None


def revenir(instance: Instance, avec_la_base: bool) -> None:
    """Remet la version précédente, sans la reconstruire ; avec la base, celle que sa copie a gardée."""
    courante = en_service(instance)
    cible = next((c for c in reversed(machine.historique(instance))
                  if c != courante and (instance.versions / c).is_dir()), None)
    if cible is None:
        raise Refus(f"{instance.dit} n'a pas de version précédente sur la machine.")
    regles = lire_regles(instance, instance.versions / cible)
    if avec_la_base and not (regles.get("base") and base.existe(base.nom_de_copie(instance, cible))):
        raise Refus(f"La base de {cible[:7]} n'a pas de copie sur la machine.")
    service.arreter(instance)
    if avec_la_base:
        base.remettre(instance, cible)
    try:
        activer(instance, cible, regles, avant=False)
    except Refus:
        if courante:
            activer(instance, courante, lire_regles(instance, instance.versions / courante), avant=False)
        raise
    machine.noter_dans_l_historique(instance, cible)
    # La branche de la machine porte ce qui tourne.
    branche = f"refs/heads/{machine.lire(instance.reglages / 'branche')}" if instance.apercu else BRANCHE
    machine.en_compte(machine.COMPTE, ["git", "-C", machine.depot(instance.os), "update-ref", branche, cible])
    print(f"{instance.dit} sert {cible[:7]}" + (", avec la base de sa copie." if avec_la_base else "."))


def elaguer(instance: Instance) -> None:
    """Garde les versions des derniers commits mis en service, jusqu'à VERSIONS_GARDEES, et les copies de leur base."""
    gardees = []
    for commit in reversed(machine.historique(instance)):
        if commit not in gardees and len(gardees) < machine.VERSIONS_GARDEES:
            gardees.append(commit)
    for dossier in (instance.versions, instance.dossier / "servis"):
        for version in dossier.iterdir() if dossier.is_dir() else []:
            if version.name not in gardees:
                machine.effacer(version)
    if base.existe(instance.base):
        base.elaguer_les_copies(instance, set(gardees))
