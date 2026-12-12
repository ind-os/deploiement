"""Les gestes, joués en root après que l'entrée a vérifié la clé."""

import getpass
import sys

from deploiement import Refus, apercus, caddy, cles, machine, mise_en_service, noms, service
from deploiement.machine import Instance

AIDE = """Les gestes, par ssh deploiement@<machine> :
  aide                                     ce texte
  <os> creer                               crée l'OS : son compte, son dépôt, ses dossiers
  <os> adresse poser [<nom>=]<domaine>     pose une adresse de l'OS ; Caddy prend son certificat
  <os> adresse poser --apercus <domaine>   pose le domaine des aperçus : <aperçu>.<domaine>, ou
                                           <aperçu>.<nom>.<domaine> pour chaque adresse nommée
  <os> secret poser [--apercus] <NOM>      pose un secret du service, ou des aperçus ; sa valeur se tape masquée
                                           (ssh -t), ou arrive sur l'entrée standard ; l'OS se relance
  <os> secret lister [--apercus]           les noms des secrets, jamais leur valeur
  <os> secret retirer [--apercus] <NOM>    retire un secret ; l'OS se relance
  <os> apercu ouvrir <branche>             ouvre l'aperçu d'une branche poussée, construit : il suit chaque push
  <os> apercu ouvrir <branche> --a-chaud   le fait tourner à chaud, par dev : chaque push le met à jour sur place,
                                           et seul le lien qui porte sa clé l'ouvre
  <os> apercu fermer <branche>             ferme l'aperçu et efface sa base ; une branche effacée ferme le sien
  <os> revenir [--avec-la-base]            remet la version précédente, sans la reconstruire ; avec la base, celle
                                           d'avant sa bascule, et ce qui y a été écrit depuis est perdu
  [<os>] cle autoriser livrer|tenir <clé>  autorise une clé SSH, pour un OS ou toute la machine : livrer pousse et
                                           ouvre des aperçus, tenir joue tout
  [<os>] cle lister                        les clés, leur empreinte, leur niveau et leur portée
  [<os>] cle retirer <empreinte>           retire une clé

Un push met l'OS en service : git push deploiement@<machine>:<os> main
"""


def aide() -> None:
    print(AIDE, end="")


def extraire_le_drapeau(mots: list[str], drapeau: str) -> tuple[list[str], bool]:
    return [m for m in mots if m != drapeau], drapeau in mots


def creer(os_: str) -> None:
    """Crée l'OS pas à pas ; chaque pas déjà fait est sauté, et ses réglages naissent en dernier."""
    if machine.existe(os_):
        raise Refus(f"L'OS {os_} existe déjà sur cette machine.")
    depot = machine.depot(os_)
    depot.parent.mkdir(mode=0o755, exist_ok=True)
    if not (depot / "HEAD").exists():
        depot.mkdir(mode=0o700, exist_ok=True)
        machine.jouer(["chown", f"{machine.COMPTE}:{machine.COMPTE}", depot])
        machine.en_compte(machine.COMPTE, ["git", "init", "--quiet", "--bare", "--initial-branch=main", depot])
        machine.en_compte(machine.COMPTE, ["git", "-C", depot, "config", "core.hooksPath", machine.CROCHETS])
        machine.en_compte(machine.COMPTE, ["git", "-C", depot, "config", "receive.fsckObjects", "true"])
    machine.preparer(Instance(os_))
    print(f"L'OS {os_} est créé. Il se met en service par un push :")
    print(f"  git push deploiement@<machine>:{os_} main")
    print(f"Ses adresses se posent par : ssh deploiement@<machine> {os_} adresse poser <domaine>")


def noms_declares(os_: str) -> list[str] | None:
    """Les noms d'adresses que déclare l'os.toml de la version en service, s'il y en a une."""
    instance = Instance(os_)
    commit = mise_en_service.en_service(instance)
    if commit is None:
        return None
    return mise_en_service.lire_regles(instance, instance.versions / commit).get("adresses", [])


def adresse(os_: str, mots: list[str]) -> None:
    mots, pour_les_apercus = extraire_le_drapeau(mots, "--apercus")
    if len(mots) != 2 or mots[0] != "poser":
        raise Refus(f"Usage : ssh deploiement@<machine> {os_} adresse poser [--apercus] [<nom>=]<domaine>")
    if pour_les_apercus:
        domaine = noms.domaine(mots[1])
        machine.ecrire(machine.REGLAGES / os_ / "domaine-apercus", f"{domaine}\n")
        appliquer_aux_apercus(os_)
        print(f"Les aperçus de l'OS {os_} répondent à <aperçu>.{domaine}, ou <aperçu>.<nom>.{domaine} pour chaque "
              f"adresse nommée, quand *.{domaine} mène à la machine.")
        return
    nom, domaine = noms.adresse(mots[1])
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
        caddy.appliquer(Instance(os_))
    except Refus:
        del adresses[nom]
        machine.ecrire_adresses(os_, adresses)
        raise
    relancer(Instance(os_))
    appliquer_aux_apercus(os_)
    print(f"L'OS {os_} répond à https://{domaine}. Caddy prend son certificat quand le domaine mène à la machine.")


def appliquer_aux_apercus(os_: str) -> None:
    """Les adresses des aperçus suivent celles de l'OS et le domaine des aperçus."""
    for instance in machine.apercus(os_):
        caddy.appliquer(instance)
        relancer(instance)


def relancer(instance: Instance) -> None:
    """Une instance qui tourne se relance, pour lire son environnement."""
    if service.actif(instance):
        print(f"{instance.dit} se relance.", flush=True)
        service.demarrer(instance)


def secret(os_: str, mots: list[str]) -> None:
    mots, pour_les_apercus = extraire_le_drapeau(mots, "--apercus")
    # Le jeu des aperçus est commun à tous les aperçus de l'OS : n'importe lequel le désigne.
    jeu = Instance(os_, "-") if pour_les_apercus else Instance(os_)
    a_relancer = machine.apercus(os_) if pour_les_apercus else [Instance(os_)]
    if not machine.compte_existe(jeu.compte):
        machine.jouer(["useradd", "--system", "--user-group", "--no-create-home", "--home-dir", jeu.maison,
                       "--shell", "/usr/sbin/nologin", jeu.compte])
    match mots:
        case ["lister"]:
            for nom in sorted(machine.lire_secrets(jeu)):
                print(nom)
            return
        case ["poser", nom]:
            nom = noms.secret(nom)
            valeur = getpass.getpass(f"{nom} : ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\r\n")
            if not valeur or "\n" in valeur or "\0" in valeur:
                raise Refus("La valeur d'un secret tient sur une ligne, et n'est pas vide.")
            secrets = machine.lire_secrets(jeu)
            secrets[nom] = valeur
            message = f"Le secret {nom} est posé."
        case ["retirer", nom]:
            secrets = machine.lire_secrets(jeu)
            if secrets.pop(nom, None) is None:
                raise Refus(f"Ce jeu n'a pas de secret {nom}.")
            message = f"Le secret {nom} est retiré."
        case _:
            raise Refus(f"Usage : ssh deploiement@<machine> {os_} secret poser|lister|retirer [--apercus] [<NOM>]")
    machine.ecrire_secrets(jeu, secrets)
    for instance in a_relancer:
        relancer(instance)
    print(message)


def apercu(os_: str, mots: list[str]) -> None:
    mots, a_chaud = extraire_le_drapeau(mots, "--a-chaud")
    match mots:
        case ["ouvrir", branche]:
            apercus.ouvrir(os_, branche, a_chaud)
        case ["fermer", branche] if not a_chaud:
            apercus.fermer(os_, branche)
        case _:
            raise Refus(f"Usage : ssh deploiement@<machine> {os_} apercu ouvrir <branche> [--a-chaud] | fermer <branche>")


def jouer(os_: str | None, geste: str, mots: list[str]) -> None:
    if geste == "aide":
        return aide()
    machine.exiger_root()
    if os_ is None:
        return cles.jouer(None, mots)
    if geste == "creer" and not mots:
        return creer(os_)
    machine.exiger(os_)
    with machine.verrou(os_):
        match geste, mots:
            case "adresse", _:
                return adresse(os_, mots)
            case "secret", _:
                return secret(os_, mots)
            case "apercu", _:
                return apercu(os_, mots)
            case "cle", _:
                return cles.jouer(os_, mots)
            case "revenir", ([] | ["--avec-la-base"]):
                return mise_en_service.revenir(Instance(os_), avec_la_base=bool(mots))
    raise Refus(f"Geste inconnu : {geste} {' '.join(mots)}. Les gestes : ssh deploiement@<machine> aide")
