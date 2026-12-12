"""L'installation de l'outil sur une machine Ubuntu, depuis une copie Git de ce dépôt dans /opt/deploiement :
  sudo git clone https://<adresse de ce dépôt> /opt/deploiement
  sudo /opt/deploiement/bin/deploiement installer "ssh-ed25519 AAAA… manu"
Rejouée, elle remet chaque chose en place sans rien perdre. La clé donnée tient la machine.
"""

import os
import shutil
import stat
import subprocess
from pathlib import Path

from deploiement import Refus, machine, noms

DEPOT_CADDY = "https://dl.cloudsmith.io/public/caddy/stable"
IMPORT_CADDY = f"import {machine.CADDY}/*.caddy"


def installer(cle: str | None) -> None:
    machine.exiger_root()
    verifier_le_code()
    if shutil.which("caddy") is None:
        installer_caddy()
    if not machine.compte_existe(machine.COMPTE):
        # Le shell du compte joue la commande forcée de chaque clé ; aucune clé n'en a d'autre.
        machine.jouer(["useradd", "--system", "--user-group", "--no-create-home", "--home-dir", machine.DOSSIERS,
                       "--shell", "/bin/sh", machine.COMPTE])
    # Le dossier du compte et ses clés sont à root : une clé ne s'autorise que par un geste.
    for dossier in (machine.DOSSIERS, machine.CLES.parent, machine.REGLAGES, machine.CADDY):
        dossier.mkdir(mode=0o755, exist_ok=True)
        dossier.chmod(0o755)
    machine.CLES.touch(mode=0o644, exist_ok=True)
    # Le compte deploiement passe en root par ce seul programme, pour un geste ou une mise en service, que le
    # programme vérifie.
    regle = "".join(f"{machine.COMPTE} ALL=(root) NOPASSWD: {machine.PROGRAMME} {sous_commande} *\n"
                    for sous_commande in ("geste", "mettre-en-service"))
    provisoire = machine.SUDOERS.with_name(".deploiement.neuf")
    provisoire.write_text(regle)
    provisoire.chmod(0o440)
    machine.jouer(["visudo", "-cqf", provisoire])
    provisoire.replace(machine.SUDOERS)
    caddyfile = machine.CADDYFILE.read_text()
    if IMPORT_CADDY not in caddyfile.splitlines():
        machine.ecrire(machine.CADDYFILE, caddyfile.rstrip("\n") + f"\n{IMPORT_CADDY}\n")
        machine.jouer(["systemctl", "reload", "caddy"])
    if cle:
        autoriser(noms.cle_publique(cle))
    version = machine.jouer(["git", "-C", machine.CODE, "describe", "--always", "--dirty"]).stdout.strip()
    print(f"L'outil de déploiement est installé, à la version {version}. Les gestes : ssh deploiement@<machine> aide")


def verifier_le_code() -> None:
    """Le compte deploiement passe root par le programme : son code n'est écrit que par root."""
    for chemin in (machine.CODE, *machine.CODE.rglob("*")):
        if chemin.is_symlink() or ".git" in chemin.relative_to(machine.CODE).parts:
            continue
        etat = chemin.stat()
        if etat.st_uid != 0 or etat.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            raise Refus(f"{chemin} doit appartenir à root, sans droit d'écriture pour d'autres.")


def installer_caddy() -> None:
    """Caddy, par le dépôt de paquets de son éditeur."""
    cle = "/usr/share/keyrings/caddy-stable-archive-keyring.gpg"
    gpg = subprocess.run(["curl", "-1sLf", f"{DEPOT_CADDY}/gpg.key"], capture_output=True, check=True).stdout
    subprocess.run(["gpg", "--dearmor", "--yes", "-o", cle], input=gpg, check=True)
    liste = subprocess.run(["curl", "-1sLf", f"{DEPOT_CADDY}/debian.deb.txt"], capture_output=True, check=True).stdout
    Path("/etc/apt/sources.list.d/caddy-stable.list").write_bytes(liste)
    env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
    subprocess.run(["apt-get", "update", "-q"], check=True, env=env)
    subprocess.run(["apt-get", "install", "-y", "-q", "caddy"], check=True, env=env)


def autoriser(cle: str) -> None:
    """Autorise une clé qui tient la machine, si elle ne l'est pas déjà."""
    corps = cle.split()[1]
    lignes = machine.CLES.read_text().splitlines()
    if any(corps in ligne.split() for ligne in lignes):
        print("Cette clé est déjà autorisée.")
        return
    lignes.append(f'command="{machine.PROGRAMME} entree tenir",restrict {cle}')
    machine.ecrire(machine.CLES, "".join(f"{ligne}\n" for ligne in lignes))
    print("Cette clé tient la machine.")
