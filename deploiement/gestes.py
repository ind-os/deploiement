"""Les gestes sur un OS, joués en root après que l'entrée a vérifié la clé."""

from deploiement import Refus, caddy, machine, noms

AIDE = """Les gestes, par ssh deploiement@<machine> :
  aide                                   ce texte
  <os> creer                             crée l'OS : son compte, son dépôt, ses dossiers
  <os> adresse poser [<nom>=]<domaine>   pose une adresse de l'OS ; Caddy prend son certificat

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
        machine.jouer(["useradd", "--system", "--user-group", "--no-create-home", "--home-dir", machine.dossier(os_),
                       "--shell", "/usr/sbin/nologin", compte])
    machine.dossier(os_).mkdir(mode=0o755, exist_ok=True)
    depot = machine.depot(os_)
    if not (depot / "HEAD").exists():
        depot.mkdir(mode=0o700, exist_ok=True)
        machine.jouer(["chown", f"{machine.COMPTE}:{machine.COMPTE}", depot])
        machine.en_compte(machine.COMPTE, ["git", "init", "--quiet", "--bare", "--initial-branch=main", depot])
        machine.en_compte(machine.COMPTE, ["git", "-C", depot, "config", "core.hooksPath", machine.CROCHETS])
        machine.en_compte(machine.COMPTE, ["git", "-C", depot, "config", "receive.fsckObjects", "true"])
    machine.versions(os_).mkdir(mode=0o755, exist_ok=True)
    machine.jouer(["chown", f"{compte}:{compte}", machine.versions(os_)])
    reglages = machine.reglages(os_)
    reglages.mkdir(mode=0o750, exist_ok=True)
    machine.jouer(["chown", f"root:{compte}", reglages])
    print(f"L'OS {os_} est créé. Il se met en service par un push :")
    print(f"  git push deploiement@<machine>:{os_} main")
    print(f"Ses adresses se posent par : ssh deploiement@<machine> {os_} adresse poser <domaine>")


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
        adresses[nom] = domaine
        machine.recharger_caddy(os_, caddy.configuration(os_, adresses, machine.dossier(os_) / "servi"))
        machine.ecrire_adresses(os_, adresses)
    suite = "" if (machine.dossier(os_) / "servi").exists() else ", dès son premier push"
    print(f"L'OS {os_} répond à https://{domaine}{suite}. Caddy prend son certificat quand le domaine mène à la machine.")


def jouer(os_: str, geste: str, mots: list[str]) -> None:
    if geste == "aide":
        return aide()
    machine.exiger_root()
    if geste == "creer" and not mots:
        return creer(os_)
    machine.exiger(os_)
    if geste == "adresse":
        return adresse(os_, mots)
    raise Refus(f"Geste inconnu : {geste}. Les gestes : ssh deploiement@<machine> aide")
