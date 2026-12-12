"""Les sous-commandes du programme bin/deploiement :
  installer [<clé publique>]          root : installe l'outil sur la machine ; la clé donnée tient la machine
  entree <niveau> [<os>]              la commande forcée de chaque clé du compte deploiement : elle lit la demande
                                      du client, vérifie que la clé la permet, puis la joue
  geste <niveau> <os|""> <demande>    root, par l'entrée : joue un geste
  recevoir                            le crochet pre-receive d'un dépôt nu
  recu                                le crochet post-receive d'un dépôt nu
  mettre-en-service <os> <commit> [<aperçu>]
                                      root, par recevoir : met en service la version que l'entrée standard porte en tar
  suivre <os> <aperçu> <commit>       root, par recu : met à jour sur place un aperçu à chaud
  lancer <os> [<aperçu>]              sous le compte de l'instance, par systemd : lance la version en service, ou dev
                                      dans le dossier d'un aperçu à chaud
  sauvegarder                         root, par le timer de chaque nuit : sauvegarde chaque OS qui a une destination
  surveiller                          root, par le timer des cinq minutes : appelle l'adresse de surveillance si la
                                      machine va bien
"""

import os
import signal
import subprocess
import sys

from deploiement import (Refus, apercus, demande, droits, etat, gestes, installation, machine, mise_en_service, noms,
                         os_toml, sauvegardes)
from deploiement.machine import Instance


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
            case ["recu"]:
                mise_en_service.recu()
            case ["mettre-en-service", os_, commit, *apercu] if len(apercu) <= 1:
                mettre_en_service(noms.nom_os(os_), noms.commit(commit), *map(noms.apercu, apercu))
            case ["suivre", os_, apercu, commit]:
                suivre(noms.nom_os(os_), noms.apercu(apercu), noms.commit(commit))
            case ["lancer", os_, *apercu] if len(apercu) <= 1:
                lancer(Instance(noms.nom_os(os_), *map(noms.apercu, apercu)))
            case ["sauvegarder"]:
                machine.exiger_root()
                sauvegardes.sauvegarder_tout()
            case ["surveiller"]:
                machine.exiger_root()
                etat.surveiller()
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


def mettre_en_service(os_: str, commit: str, apercu: str | None = None) -> None:
    """En root, par le crochet pre-receive : l'OS, ou l'aperçu ouvert qu'il nomme."""
    machine.exiger_root()
    machine.exiger(os_)
    instance = Instance(os_, apercu)
    if apercu and not machine.ouvert(instance):
        raise Refus(f"{instance.dit} n'est pas ouvert.")
    with machine.verrou(os_):
        mise_en_service.mettre_en_service(instance, commit, sys.stdin.buffer)


def suivre(os_: str, apercu: str, commit: str) -> None:
    """En root, par le crochet post-receive."""
    machine.exiger_root()
    machine.exiger(os_)
    with machine.verrou(os_):
        apercus.suivre(os_, apercu, commit, sys.stdin.buffer)


def lancer(instance: Instance) -> None:
    """Sous le compte de l'instance : la commande lancer de la version en service, dans son dossier, ou dev dans le
    dossier d'un aperçu à chaud ; avec ses outils et son environnement."""
    a_chaud = (instance.reglages / "a-chaud").exists()
    dossier = instance.chaud if a_chaud else (instance.dossier / "courante").resolve()
    regles = os_toml.lire((dossier / "os.toml").read_text())
    os.chdir(dossier)
    sys.exit(relayer(machine.par_mise(regles["dev" if a_chaud else "lancer"]), machine.environnement(instance, regles)))


def relayer(commande: list[str], env: dict[str, str]) -> int:
    """Joue la commande et relaie sa sortie d'erreur ligne à ligne, préfixée de <4> : le journal de systemd range
    chacune de ces lignes en avertissement, que erreurs lit. Le signal d'arrêt passe à la commande."""
    programme = subprocess.Popen(commande, env=env, stdin=subprocess.DEVNULL, stderr=subprocess.PIPE)
    signal.signal(signal.SIGTERM, lambda *_: programme.terminate())
    signal.signal(signal.SIGINT, lambda *_: programme.send_signal(signal.SIGINT))
    for ligne in programme.stderr:
        sys.stderr.buffer.write(b"<4>" + ligne)
        sys.stderr.buffer.flush()
    code = programme.wait()
    # Un arrêt demandé finit bien ; un autre signal se dit comme le shell le dit.
    return 0 if code == -signal.SIGTERM else 128 - code if code < 0 else code
