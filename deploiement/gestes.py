"""Les gestes sur un OS, joués en root après que l'entrée a vérifié la clé."""

import getpass
import sys

from deploiement import Refus, caddy, machine, mise_en_service, noms, service

AIDE = """Les gestes, par ssh deploiement@<machine> :
  aide                                   ce texte
  <os> creer                             crée l'OS : son compte, son dépôt, ses dossiers
  <os> adresse poser [<nom>=]<domaine>   pose une adresse de l'OS ; Caddy prend son certificat
  <os> secret poser <NOM>                pose un secret, dont la valeur se tape masquée (ssh -t), ou arrive sur
                                         l'entrée standard ; l'OS se relance
  <os> secret lister                     les noms des secrets, jamais leur valeur
  <os> secret retirer <NOM>              retire un secret ; l'OS se relance
  <os> revenir [--avec-la-base]          remet la version précédente, sans la reconstruire ; avec la base, celle
                                         d'avant sa bascule, et ce qui y a été écrit depuis est perdu

Un push met l'OS en service : git push deploiement@<machine>:<os> main
"""


def aide() -> None:
    print(AIDE, end="")


def creer(os_: str) -> None:
    """Crée l'OS pas à pas ; chaque pas déjà fait est sauté, et ses réglages naissent en dernier."""
    if machine.existe(os_):
        raise Refus(f"L'OS {os_} existe déjà sur cette machine.")
    compte = machine.compte(os_)
    if not machine.compte_existe(compte):
        machine.jouer(["useradd", "--system", "--user-group", "--no-create-home", "--home-dir", machine.maison(os_),
                       "--shell", "/usr/sbin/nologin", compte])
    machine.dossier(os_).mkdir(mode=0o755, exist_ok=True)
    depot = machine.depot(os_)
    if not (depot / "HEAD").exists():
        depot.mkdir(mode=0o700, exist_ok=True)
        machine.jouer(["chown", f"{machine.COMPTE}:{machine.COMPTE}", depot])
        machine.en_compte(machine.COMPTE, ["git", "init", "--quiet", "--bare", "--initial-branch=main", depot])
        machine.en_compte(machine.COMPTE, ["git", "-C", depot, "config", "core.hooksPath", machine.CROCHETS])
        machine.en_compte(machine.COMPTE, ["git", "-C", depot, "config", "receive.fsckObjects", "true"])
    machine.preparer_les_dossiers(os_)
    reglages = machine.reglages(os_)
    reglages.mkdir(mode=0o750, exist_ok=True)
    machine.jouer(["chown", f"root:{compte}", reglages])
    print(f"L'OS {os_} est créé. Il se met en service par un push :")
    print(f"  git push deploiement@<machine>:{os_} main")
    print(f"Ses adresses se posent par : ssh deploiement@<machine> {os_} adresse poser <domaine>")


def noms_declares(os_: str) -> list[str] | None:
    """Les noms d'adresses que déclare l'os.toml de la version en service, s'il y en a une."""
    commit = mise_en_service.en_service(os_)
    if commit is None:
        return None
    return mise_en_service.lire_regles(os_, machine.versions(os_) / commit).get("adresses", [])


def adresse(os_: str, mots: list[str]) -> None:
    if len(mots) != 2 or mots[0] != "poser":
        raise Refus(f"Usage : ssh deploiement@<machine> {os_} adresse poser [<nom>=]<domaine>")
    nom, domaine = noms.adresse(mots[1])
    with machine.verrou(os_):
        adresses = machine.lire_adresses(os_)
        for autre in machine.tous_les_os():
            for nom_pris, domaine_pris in machine.lire_adresses(autre).items():
                if domaine_pris == domaine and (autre, nom_pris) != (os_, nom):
                    raise Refus(f"{domaine} est déjà une adresse de l'OS {autre}.")
        if any(bool(n) != bool(nom) for n in adresses):
            raise Refus(f"L'OS {os_} a une seule adresse, sans nom, ou des adresses toutes nommées.")
        declares = noms_declares(os_)
        if declares is not None and nom and nom not in declares:
            raise Refus(f"os.toml ne déclare pas l'adresse {nom} : {', '.join(declares) or 'aucune adresse nommée'}.")
        if declares and not nom:
            raise Refus(f"L'OS {os_} nomme ses adresses : adresse poser <nom>=<domaine>, parmi {', '.join(declares)}.")
        adresses[nom] = domaine
        machine.ecrire_adresses(os_, adresses)
        try:
            caddy.appliquer(os_)
        except Refus:
            del adresses[nom]
            machine.ecrire_adresses(os_, adresses)
            raise
        relancer(os_)
    print(f"L'OS {os_} répond à https://{domaine}. Caddy prend son certificat quand le domaine mène à la machine.")


def relancer(os_: str) -> None:
    """Un OS qui tourne se relance, pour lire son environnement."""
    if service.actif(os_):
        print(f"L'OS {os_} se relance.", flush=True)
        service.demarrer(os_)


def secret(os_: str, mots: list[str]) -> None:
    match mots:
        case ["lister"]:
            for nom in sorted(machine.lire_secrets(os_)):
                print(nom)
        case ["poser", nom]:
            nom = noms.secret(nom)
            valeur = getpass.getpass(f"{nom} : ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\r\n")
            if not valeur or "\n" in valeur or "\0" in valeur:
                raise Refus("La valeur d'un secret tient sur une ligne, et n'est pas vide.")
            with machine.verrou(os_):
                secrets = machine.lire_secrets(os_)
                secrets[nom] = valeur
                machine.ecrire_secrets(os_, secrets)
                relancer(os_)
            print(f"Le secret {nom} est posé.")
        case ["retirer", nom]:
            with machine.verrou(os_):
                secrets = machine.lire_secrets(os_)
                if secrets.pop(nom, None) is None:
                    raise Refus(f"L'OS {os_} n'a pas de secret {nom}.")
                machine.ecrire_secrets(os_, secrets)
                relancer(os_)
            print(f"Le secret {nom} est retiré.")
        case _:
            raise Refus(f"Usage : ssh deploiement@<machine> {os_} secret poser|lister|retirer [<NOM>]")


def jouer(os_: str, geste: str, mots: list[str]) -> None:
    if geste == "aide":
        return aide()
    machine.exiger_root()
    if geste == "creer" and not mots:
        return creer(os_)
    machine.exiger(os_)
    match geste, mots:
        case "adresse", _:
            return adresse(os_, mots)
        case "secret", _:
            return secret(os_, mots)
        case "revenir", ([] | ["--avec-la-base"]):
            return mise_en_service.revenir(os_, avec_la_base=bool(mots))
    raise Refus(f"Geste inconnu : {geste} {' '.join(mots)}. Les gestes : ssh deploiement@<machine> aide")
