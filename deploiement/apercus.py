"""Les aperçus : l'OS d'une branche, ouvert à la demande, à <aperçu>.<domaine des aperçus>.

- **Construit**, il se met en service comme l'OS, par la même mécanique, et suit chaque push de sa branche.
- **À chaud**, il lance la commande dev dans un seul dossier, chaud/, que chaque push de sa branche met à jour sur
  place, une fois la branche avancée : dev recharge. Seul le lien qui porte sa clé l'ouvre. Rouvert à chaud, il se
  reconstruit ; rouvert construit, il redevient construit. Il garde sa base d'une façon à l'autre.

Sa base naît vide et se remplit une fois par demo. Il lit le jeu de secrets des aperçus de l'OS.
"""

import secrets
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path

from deploiement import Refus, base, caddy, machine, mise_en_service, noms, service
from deploiement.machine import Instance


@contextmanager
def archive_de(os_: str, commit: str):
    """L'archive tar d'un commit du dépôt nu, tirée sous le compte deploiement."""
    processus = subprocess.Popen(["runuser", "-u", machine.COMPTE, "--", "git", "-C", str(machine.depot(os_)),
                                  "archive", "--format=tar", commit], stdout=subprocess.PIPE)
    try:
        yield processus.stdout
    finally:
        processus.stdout.close()
        processus.wait()


def commit_de(os_: str, branche: str) -> str:
    resultat = subprocess.run(["runuser", "-u", machine.COMPTE, "--", "git", "-C", str(machine.depot(os_)),
                               "rev-parse", "--verify", "--quiet", f"refs/heads/{branche}^{{commit}}"],
                              capture_output=True, text=True)
    if resultat.returncode != 0:
        raise Refus(f"La machine n'a pas de branche {branche} : git push deploiement@<machine>:{os_} {branche}")
    return noms.commit(resultat.stdout.strip())


def instance_de(os_: str, branche: str) -> Instance:
    instance = Instance(os_, noms.slug(branche))
    base.verifier_le_nom(instance)
    deja = machine.lire(instance.reglages / "branche")
    if deja not in (None, branche):
        raise Refus(f"L'aperçu {instance.apercu} est déjà celui de la branche {deja}.")
    return instance


def ouvrir(os_: str, branche: str, a_chaud: bool) -> None:
    branche = noms.branche(branche)
    if machine.domaine_des_apercus(os_) is None:
        raise Refus(f"Le domaine des aperçus de l'OS {os_} n'est pas posé : {os_} adresse poser --apercus <domaine>")
    instance = instance_de(os_, branche)
    commit = commit_de(os_, branche)
    nouveau = not machine.ouvert(instance)
    try:
        machine.preparer(instance)
        machine.ecrire(instance.reglages / "branche", f"{branche}\n")
        with archive_de(os_, commit) as archive:
            if a_chaud:
                ouvrir_a_chaud(instance, commit, archive)
            else:
                ouvrir_construit(instance, commit, archive)
    except Refus:
        if nouveau:
            fermer_instance(instance)
        raise


def ouvrir_construit(instance: Instance, commit: str, archive) -> None:
    """Met en service le commit de la branche ; un aperçu à chaud redevient construit, ou reste à chaud s'il échoue."""
    cle = caddy.cle_a_chaud(instance)
    try:
        mise_en_service.mettre_en_service(instance, commit, archive)
    except Refus:
        if cle:
            machine.ecrire(instance.reglages / "a-chaud", f"{cle}\n", mode=0o600)
            demarrer_a_chaud(instance)
            print(f"{instance.dit} reste à chaud.")
        raise
    if instance.chaud.exists():
        machine.en_compte(instance.compte, ["rm", "-rf", "--", instance.chaud])


def ouvrir_a_chaud(instance: Instance, commit: str, archive) -> None:
    """Extrait la branche dans chaud/, la construit, et lance dev sur la base de l'aperçu. Un aperçu déjà à chaud
    s'arrête le temps de se reconstruire."""
    if caddy.cle_a_chaud(instance):
        service.arreter(instance)
    mise_en_service.extraire_dans(instance, archive, instance.chaud)
    regles = mise_en_service.lire_regles(instance, instance.chaud)
    if "dev" not in regles:
        raise Refus("os.toml ne dit pas dev : l'OS ne tourne pas à chaud.")
    noter_les_fichiers(instance, fichiers_de(instance.chaud))
    mise_en_service.preparer_la_version(instance, instance.chaud, regles)
    if "construire" in regles:
        machine.jouer_commande(instance, instance.chaud, regles, "construire")
    courante = mise_en_service.en_service(instance)
    service.arreter(instance)
    try:
        mise_en_service.preparer_la_base(instance, regles, instance.chaud)
        if "avant" in regles:
            machine.jouer_commande(instance, instance.chaud, regles, "avant")
        if not caddy.cle_a_chaud(instance):
            machine.ecrire(instance.reglages / "a-chaud", f"{secrets.token_hex(16)}\n", mode=0o600)
        (instance.dossier / "servi").unlink(missing_ok=True)
        demarrer_a_chaud(instance)
    except Refus:
        service.arreter(instance)
        (instance.reglages / "a-chaud").unlink(missing_ok=True)
        if courante:
            mise_en_service.activer(instance, courante,
                                    mise_en_service.lire_regles(instance, instance.versions / courante), avant=False)
            print(f"{instance.dit} reste construit, sur {courante[:7]}.")
        raise
    machine.ecrire(instance.reglages / "commit-a-chaud", f"{commit}\n")
    print(f"{instance.dit} tourne à chaud, sur {commit[:7]}{mise_en_service.dire_les_adresses(instance)}")


def demarrer_a_chaud(instance: Instance) -> None:
    service.demarrer(instance)
    caddy.appliquer(instance)


def fichiers_de(dossier: Path) -> list[str]:
    """Les fichiers d'une archive extraite, relatifs à son dossier, les liens compris."""
    return sorted(str((parent / nom).relative_to(dossier)) for parent, dossiers, fichiers in dossier.walk()
                  for nom in fichiers + [d for d in dossiers if (parent / d).is_symlink()])


def noter_les_fichiers(instance: Instance, fichiers: list[str]) -> None:
    """Les fichiers que la branche porte dans chaud/ : un push suivant efface ceux qu'il ne porte plus."""
    machine.ecrire(instance.reglages / "fichiers-a-chaud", "".join(f"{f}\n" for f in fichiers))


def suivre(os_: str, apercu: str, commit: str, archive) -> None:
    """Met à jour chaud/ sur place : les fichiers de la branche y entrent, ceux qu'elle ne porte plus en sortent, et ce
    que la branche ne suit pas, comme les dépendances installées, reste. dev voit les fichiers changés et recharge."""
    instance = Instance(os_, apercu)
    if not caddy.cle_a_chaud(instance):
        raise Refus(f"{instance.dit} ne tourne pas à chaud.")
    provisoire = instance.dossier / f".{commit}"
    mise_en_service.extraire_dans(instance, archive, provisoire)
    try:
        avant = set((machine.lire(instance.reglages / "fichiers-a-chaud") or "").split("\n")) - {""}
        apres = fichiers_de(provisoire)
        partis = sorted(avant - set(apres))
        if partis:
            machine.en_compte(instance.compte, ["rm", "-f", "--", *partis], cwd=instance.chaud)
        machine.en_compte(instance.compte, ["rsync", "-rlt", "--checksum", f"{provisoire}/", f"{instance.chaud}/"])
    finally:
        machine.en_compte(instance.compte, ["rm", "-rf", "--", provisoire])
    noter_les_fichiers(instance, apres)
    machine.ecrire(instance.reglages / "commit-a-chaud", f"{commit}\n")
    print(f"{instance.dit} suit {commit[:7]}, à chaud.")


def fermer(os_: str, branche: str) -> None:
    instance = Instance(os_, noms.slug(branche))
    if not machine.ouvert(instance):
        raise Refus(f"{instance.dit} n'est pas ouvert.")
    fermer_instance(instance)
    print(f"{instance.dit} est fermé : son programme, ses adresses, sa base et ses dossiers sont effacés.")


def fermer_instance(instance: Instance) -> None:
    service.retirer(instance)
    machine.recharger_caddy(instance, None)
    if base.existe(instance.base) or base.copies(instance):
        base.effacer(instance)
    if instance.dossier.is_dir():
        for enfant in instance.dossier.iterdir():
            if enfant.is_dir() and not enfant.is_symlink():
                machine.en_compte(instance.compte, ["rm", "-rf", "--", enfant])
            else:
                enfant.unlink()
        instance.dossier.rmdir()
    shutil.rmtree(instance.reglages, ignore_errors=True)
