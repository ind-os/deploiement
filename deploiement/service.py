"""Le programme d'un OS qui se lance : systemd le démarre au démarrage de la machine et le relance s'il tombe. Il joue
bin/deploiement lancer <os> sous le compte de l'OS, qui lance la commande lancer de la version en service."""

import socket
import subprocess
import time
from pathlib import Path

from deploiement import Refus, machine

# Le temps qu'a une version pour écouter sur son port, en secondes.
ATTENTE = 120


def chemin(os_: str) -> Path:
    return Path("/etc/systemd/system") / machine.unite(os_)


def configuration(os_: str) -> str:
    nom = machine.compte(os_)
    return f"""[Unit]
Description=L'OS {os_}
After=network-online.target postgresql.service
Wants=network-online.target

[Service]
User={nom}
Group={nom}
ExecStart={machine.PROGRAMME} lancer {os_}
Restart=on-failure
RestartSec=2
NoNewPrivileges=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
"""


def actif(os_: str) -> bool:
    return subprocess.run(["systemctl", "is-active", "-q", machine.unite(os_)]).returncode == 0


def arreter(os_: str) -> None:
    if chemin(os_).exists():
        machine.jouer(["systemctl", "stop", machine.unite(os_)])


def retirer(os_: str) -> None:
    """Un OS qui sert un dossier n'a pas de programme."""
    if chemin(os_).exists():
        machine.jouer(["systemctl", "disable", "-q", "--now", machine.unite(os_)])
        chemin(os_).unlink()
        machine.jouer(["systemctl", "daemon-reload"])


def demarrer(os_: str) -> None:
    """Démarre le programme de l'OS et attend qu'il écoute sur son port. S'il tombe avant, ses dernières lignes partent
    à qui a demandé le geste, et le geste est refusé."""
    texte = configuration(os_)
    if not chemin(os_).exists() or chemin(os_).read_text() != texte:
        machine.ecrire(chemin(os_), texte)
        machine.jouer(["systemctl", "daemon-reload"])
    unite = machine.unite(os_)
    machine.jouer(["systemctl", "enable", "-q", unite])
    machine.jouer(["systemctl", "reset-failed", unite])
    debut, heure = time.monotonic(), int(time.time())
    machine.jouer(["systemctl", "restart", unite])
    port = machine.port(os_)
    while time.monotonic() - debut < ATTENTE:
        relances = machine.jouer(["systemctl", "show", "-p", "NRestarts", "--value", unite]).stdout.strip()
        if not actif(os_) or relances != "0":
            break
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            return
        except OSError:
            time.sleep(1)
    journal = subprocess.run(["journalctl", "-u", unite, f"--since=@{heure}", "-n", "30", "--no-pager", "-o", "cat"],
                             capture_output=True, text=True).stdout
    arreter(os_)
    raise Refus(f"L'OS {os_} ne répond pas sur son port {port} :\n{journal.rstrip()}")
