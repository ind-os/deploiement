"""Le programme d'une instance qui se lance : systemd le démarre au démarrage de la machine et le relance s'il tombe. Il
joue bin/deploiement lancer <os> [<aperçu>] sous le compte de l'instance, qui lance la commande lancer de la version
en service, ou dev pour un aperçu à chaud."""

import socket
import subprocess
import time
from pathlib import Path

from deploiement import Refus, machine
from deploiement.machine import Instance

# Le temps qu'a une version pour écouter sur son port, en secondes.
ATTENTE = 120


def chemin(instance: Instance) -> Path:
    return Path("/etc/systemd/system") / instance.unite


def configuration(instance: Instance) -> str:
    nom = instance.compte
    lancer = " ".join(filter(None, (str(machine.PROGRAMME), "lancer", instance.os, instance.apercu)))
    return f"""[Unit]
Description={instance.dit}
After=network-online.target postgresql.service
Wants=network-online.target

[Service]
User={nom}
Group={nom}
ExecStart={lancer}
SyslogIdentifier={instance.nom}
Restart=on-failure
RestartSec=2
NoNewPrivileges=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
"""


def actif(instance: Instance) -> bool:
    return subprocess.run(["systemctl", "is-active", "-q", instance.unite]).returncode == 0


def arreter(instance: Instance) -> None:
    if chemin(instance).exists():
        machine.jouer(["systemctl", "stop", instance.unite])


def retirer(instance: Instance) -> None:
    """Une instance qui sert un dossier, ou qui se ferme, n'a pas de programme."""
    if chemin(instance).exists():
        machine.jouer(["systemctl", "disable", "-q", "--now", instance.unite])
        chemin(instance).unlink()
        machine.jouer(["systemctl", "daemon-reload"])


def demarrer(instance: Instance) -> None:
    """Démarre le programme de l'instance et attend qu'il écoute sur son port. S'il tombe avant, ses dernières lignes
    partent à qui a demandé le geste, et le geste est refusé."""
    texte = configuration(instance)
    if not chemin(instance).exists() or chemin(instance).read_text() != texte:
        machine.ecrire(chemin(instance), texte)
        machine.jouer(["systemctl", "daemon-reload"])
    unite = instance.unite
    machine.jouer(["systemctl", "enable", "-q", unite])
    machine.jouer(["systemctl", "reset-failed", unite])
    debut, heure = time.monotonic(), int(time.time())
    machine.jouer(["systemctl", "restart", unite])
    port = machine.port(instance)
    while time.monotonic() - debut < ATTENTE:
        relances = machine.jouer(["systemctl", "show", "-p", "NRestarts", "--value", unite]).stdout.strip()
        if not actif(instance) or relances != "0":
            break
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            return
        except OSError:
            time.sleep(1)
    journal = subprocess.run(["journalctl", "-u", unite, f"--since=@{heure}", "-n", "30", "--no-pager", "-o", "cat"],
                             capture_output=True, text=True).stdout
    arreter(instance)
    raise Refus(f"{instance.dit} ne répond pas sur son port {port} :\n{journal.rstrip()}")
