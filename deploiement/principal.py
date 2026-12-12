"""Les sous-commandes du programme bin/deploiement :
  installer [<clé publique>]          root : installe l'outil sur la machine ; la clé donnée tient la machine
  entree <niveau> [<os>]              la commande forcée de chaque clé du compte deploiement : elle lit la demande
                                      du client, vérifie que la clé la permet, puis la joue
  geste <niveau> <os|""> <demande>    root, par l'entrée : joue un geste
  recevoir                            le crochet pre-receive d'un dépôt nu
  mettre-en-service <os> <commit>     root, par recevoir : met en service la version que l'entrée standard porte en tar
  lancer <os>                         sous le compte de l'OS, par systemd : lance la version en service
"""

import os
import subprocess
import sys

from deploiement import Refus, demande, droits, gestes, installation, machine, mise_en_service, noms, os_toml


def principal(arguments: list[str]) -> int:
    try:
        match arguments:
            case ["installer"]:
                installation.installer(None)
            case ["installer", cle]:
                installation.installer(cle)
            case ["entree", niveau, *portee] if niveau in droits.NIVEAUX and len(portee) <= 1:
                entree(niveau, noms.nom_os(portee[0]) if portee else "")
            case ["geste", niveau, portee, commande] if niveau in droits.NIVEAUX:
                geste(niveau, noms.nom_os(portee) if portee else "", commande)
            case ["recevoir"]:
                mise_en_service.recevoir()
            case ["mettre-en-service", os_, commit]:
                mise_en_service.mettre_en_service(os_, commit)
            case ["lancer", os_]:
                lancer(noms.nom_os(os_))
            case _:
                raise Refus(__doc__)
    except Refus as refus:
        print(refus, file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as erreur:
        print(f"{' '.join(map(str, erreur.cmd))} échoue.", file=sys.stderr)
        return 1
    return 0


def entree(niveau: str, portee: str) -> None:
    """Sous le compte deploiement. Un push se reçoit ici, dans le dépôt nu ; un geste passe en root."""
    commande = os.environ.get("SSH_ORIGINAL_COMMAND", "")
    lue = demande.lire(commande)
    droits.autoriser(niveau, portee, lue.os, lue.geste)
    if lue.geste == "pousser":
        machine.exiger(lue.os)
        os.execvp("git-receive-pack", ["git-receive-pack", str(machine.depot(lue.os))])
    os.execv("/usr/bin/sudo", ["sudo", "-n", str(machine.PROGRAMME), "geste", niveau, portee, commande])


def geste(niveau: str, portee: str, commande: str) -> None:
    """En root : la demande se relit et se vérifie à nouveau, puis se joue."""
    lue = demande.lire(commande)
    droits.autoriser(niveau, portee, lue.os, lue.geste)
    if lue.geste == "pousser":
        raise Refus("Un push se reçoit par l'entrée.")
    gestes.jouer(lue.os, lue.geste, lue.mots)


def lancer(os_: str) -> None:
    """Sous le compte de l'OS : la commande lancer de la version en service, dans son dossier, avec ses outils et son
    environnement."""
    version = (machine.dossier(os_) / "courante").resolve()
    regles = os_toml.lire((version / "os.toml").read_text())
    os.chdir(version)
    os.execvpe("mise", machine.par_mise(regles["lancer"]), machine.environnement(os_, regles))
