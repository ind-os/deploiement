"""L'état de la machine et de ses OS, sans rien changer, et le signal de surveillance.

etat vérifie que chaque OS tourne et répond à chacune de ses adresses, appelée depuis la machine par Caddy et son
certificat, et que son nom mène à la machine ; que sa sauvegarde a moins de 26 heures, quand il a une destination ; que
la mémoire et le disque tiennent. Les aperçus se disent, sans compter : un aperçu en panne n'alerte personne. Un OS sans
version, qu'aucun push n'a encore mis en service, se dit aussi sans compter : ses adresses ne peuvent pas encore
répondre. Un redémarrage qu'attend une mise à jour se dit, sans compter : la machine marche.

Toutes les cinq minutes, un timer joue surveiller : si la machine va bien, elle appelle l'adresse de surveillance,
posée par surveillance poser ; sinon elle se tait, et le service de surveillance avertit. Une machine morte se tait
aussi.
"""

import ipaddress
import json
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from deploiement import Refus, machine, mise_en_service, noms, sauvegardes, service
from deploiement.machine import Instance

SURVEILLANCE = machine.REGLAGES / "surveillance"
MEMOIRE = Path("/proc/meminfo")
# Ubuntu pose ce fichier quand une mise à jour attend un redémarrage, et y nomme ses paquets à côté.
REDEMARRAGE = Path("/var/run/reboot-required")
# Les seuils au-delà desquels la machine souffre.
RETARD_DE_SAUVEGARDE = 26 * 3600
MEMOIRE_MINIMUM = 500
DISQUE_MAXIMUM = 80


def adresses_de_la_machine() -> set[str]:
    """Les adresses IP publiques que portent les interfaces de la machine."""
    lu = machine.jouer(["ip", "-j", "address", "show", "scope", "global"]).stdout
    return {str(ipaddress.ip_address(a["local"]))
            for interface in json.loads(lu) for a in interface.get("addr_info", []) if "local" in a}


def verifier_l_adresse(domaine: str, locales: set[str]) -> tuple[str, bool]:
    """Ce que répond une adresse, et si elle va bien. Elle s'appelle sur la machine même, par Caddy, avec le certificat
    de son domaine ; une réponse en dessous de 500 est une réponse de l'OS."""
    try:
        resolues = {str(ipaddress.ip_address(a[4][0])) for a in socket.getaddrinfo(domaine, 443, type=socket.SOCK_STREAM)}
    except socket.gaierror:
        return "son nom ne se résout pas", False
    if not resolues & locales:
        return f"son nom mène à {', '.join(sorted(resolues))}, pas à la machine", False
    code = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "10",
                           "--resolve", f"{domaine}:443:127.0.0.1", f"https://{domaine}/"],
                          capture_output=True, text=True).stdout.strip()
    if code in ("", "000"):
        return "ne répond pas en HTTPS", False
    return code, int(code) < 500


def etat_d_une_instance(instance: Instance, locales: set[str]) -> tuple[list[str], list[str]]:
    """Les lignes d'une instance, et ce dont elle souffre. Une instance sans version ne souffre pas : ses adresses ne
    répondent qu'après son premier push, et qui pousse sait qu'il a échoué."""
    souffre = []
    commit = mise_en_service.en_service(instance)
    a_chaud = (instance.reglages / "a-chaud").exists()
    if a_chaud:
        marche = "à chaud" if service.actif(instance) else "en panne"
    elif commit is None:
        marche = "sans version"
    elif (instance.dossier / "servi").is_symlink():
        marche = "sert un dossier"
    else:
        marche = "tourne" if service.actif(instance) else "en panne"
    if marche == "en panne":
        souffre.append(f"{instance.nom} en panne")
    nom = f"  aperçu {instance.apercu}" if instance.apercu else instance.os
    lignes = [f"{nom:<28} {marche:<16} {commit[:7] if commit else ''}".rstrip()]
    for domaine in sorted(machine.adresses(instance).values()):
        reponse, bien = verifier_l_adresse(domaine, locales)
        lignes.append(f"{'':<4}https://{domaine}/  {reponse}")
        if not bien and marche != "sans version":
            souffre.append(f"{domaine} {reponse}")
    return lignes, souffre


def etat_de_la_sauvegarde(os_: str) -> tuple[str, list[str]]:
    if not sauvegardes.destination(os_).exists():
        return f"{'':<4}sans destination de sauvegarde : rien n'est sauvegardé", []
    quand = sauvegardes.derniere(os_)
    ligne = f"{'':<4}{sauvegardes.dire_la_derniere(os_)}"
    if quand is None:
        return ligne, [f"{os_} sans sauvegarde réussie depuis cette machine"]
    if time.time() - quand > RETARD_DE_SAUVEGARDE:
        return ligne, [f"{os_} sans sauvegarde depuis 26 heures"]
    return ligne, []


def etat_d_un_os(os_: str, locales: set[str]) -> tuple[list[str], list[str]]:
    lignes, souffre = etat_d_une_instance(Instance(os_), locales)
    ligne, retard = etat_de_la_sauvegarde(os_)
    lignes.append(ligne)
    for apercu in machine.apercus(os_):
        lignes += etat_d_une_instance(apercu, locales)[0]
    return lignes, souffre + retard


def etat_de_la_machine() -> tuple[list[str], list[str]]:
    memoire = next(int(l.split()[1]) // 1024 for l in MEMOIRE.read_text().splitlines()
                   if l.startswith("MemAvailable:"))
    disque = shutil.disk_usage("/")
    part = round(100 * disque.used / disque.total)
    lignes = [f"machine{'':<21} mémoire disponible {memoire} Mo, disque utilisé {part} %",
              f"machine{'':<21} surveillance " + ("posée" if SURVEILLANCE.exists() else "non posée")]
    if REDEMARRAGE.exists():
        paquets = sorted(set((machine.lire(REDEMARRAGE.with_suffix(".pkgs")) or "").split()))
        lignes.append(f"machine{'':<21} redémarrage attendu par une mise à jour"
                      + (f" : {', '.join(paquets)}" if paquets else ""))
    souffre = []
    if memoire < MEMOIRE_MINIMUM:
        souffre.append(f"mémoire disponible sous {MEMOIRE_MINIMUM} Mo")
    if part > DISQUE_MAXIMUM:
        souffre.append(f"disque utilisé au-delà de {DISQUE_MAXIMUM} %")
    return lignes, souffre


def mesurer(os_: str | None) -> tuple[list[str], list[str]]:
    """Les lignes de l'état, et ce dont la machine souffre : de chaque OS, ou d'un seul, puis de la machine."""
    locales = adresses_de_la_machine()
    lignes, souffre = [], []
    for nom in [os_] if os_ else machine.tous_les_os():
        l, s = etat_d_un_os(nom, locales)
        lignes += l
        souffre += s
    l, s = etat_de_la_machine()
    return lignes + l, souffre + s


def etat(os_: str | None) -> None:
    lignes, souffre = mesurer(os_)
    print("\n".join(lignes), flush=True)
    qui = f"L'OS {os_}" if os_ else "La machine"
    if souffre:
        raise Refus(f"{qui} souffre : {', '.join(souffre)}.")
    print(f"{qui} va bien.")


def erreurs(os_: str, mots: list[str]) -> None:
    """Les avertissements et les erreurs des dernières 24 heures, de l'OS ou de l'aperçu d'une branche : ce que son
    programme écrit sur sa sortie d'erreur, et ce que systemd dit de ses pannes."""
    match mots:
        case []:
            instance = Instance(os_)
        case [branche]:
            instance = Instance(os_, noms.slug(branche))
            if not machine.ouvert(instance):
                raise Refus(f"{instance.dit} n'est pas ouvert.")
        case _:
            raise Refus(f"Usage : ssh deploiement@<machine> {os_} erreurs [<branche d'un aperçu>]")
    if not service.chemin(instance).exists():
        print(f"{instance.dit} n'a pas de programme qui tourne.")
        return
    lu = subprocess.run(["journalctl", "-u", instance.unite, "-p", "warning", "--since", "-24h", "-n", "200",
                         "--no-pager", "-q", "-o", "short-iso"], capture_output=True, text=True).stdout.rstrip()
    print(lu or f"{instance.dit} n'a écrit aucune erreur depuis 24 heures.")


def surveillance(mots: list[str]) -> None:
    """Pose l'adresse de surveillance, tapée masquée ou lue sur l'entrée standard : qui la connaît peut faire croire
    que la machine va bien."""
    match mots:
        case ["poser"]:
            adresse = noms.url(sauvegardes.lire_une_valeur("Adresse de surveillance"))
            machine.ecrire(SURVEILLANCE, f"{adresse}\n", mode=0o600)
            print("La surveillance est posée : toutes les cinq minutes, si la machine va bien, elle l'appelle.")
            surveiller()
        case ["retirer"]:
            SURVEILLANCE.unlink(missing_ok=True)
            print("La surveillance est retirée : la machine n'appelle plus personne.")
        case _:
            raise Refus("Usage : ssh deploiement@<machine> surveillance poser | retirer")


def surveiller() -> None:
    """Le geste du timer : appelle l'adresse de surveillance si la machine va bien."""
    adresse = machine.lire(SURVEILLANCE)
    if adresse is None:
        return
    lignes, souffre = mesurer(None)
    if souffre:
        print(f"La machine souffre, elle se tait : {', '.join(souffre)}.", file=sys.stderr)
        return
    try:
        with urllib.request.urlopen(adresse, timeout=10) as reponse:
            reponse.read()
    except OSError as erreur:
        raise Refus(f"La machine va bien, mais l'adresse de surveillance ne répond pas : {erreur}") from None
    print("La machine va bien : le signal est parti.")
