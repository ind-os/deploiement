"""L'installation de l'outil sur une machine Ubuntu, depuis une copie Git de ce dépôt dans /opt/deploiement :
  sudo git clone https://<adresse de ce dépôt> /opt/deploiement
  sudo /opt/deploiement/bin/deploiement installer "ssh-ed25519 AAAA… manu"
Elle pose Caddy, Postgres, restic et mise quand ils manquent, et les timers de la sauvegarde et de la surveillance. Rejouée, elle remet chaque chose en place sans rien perdre. La
clé donnée tient la machine.
"""

import os
import shutil
import stat
import subprocess
from pathlib import Path

from deploiement import Refus, cles, machine, sauvegardes
from deploiement.machine import Instance

# Les dépôts de paquets des éditeurs : leur clé, et la ligne de leur dépôt, où {cle} et {arch} se remplacent.
DEPOTS = {
    "caddy": ("https://dl.cloudsmith.io/public/caddy/stable/gpg.key",
              "deb [signed-by={cle}] https://dl.cloudsmith.io/public/caddy/stable/deb/debian any-version main"),
    "mise": ("https://mise.jdx.dev/gpg-key.pub", "deb [signed-by={cle} arch={arch}] https://mise.jdx.dev/deb stable main"),
}
IMPORT_CADDY = f"import {machine.CADDY}/*.caddy"
# Le dépôt de paquets du projet PostgreSQL, que pose le script de postgresql-common.
PGDG = "/etc/apt/sources.list.d/pgdg.list"
# Les mises à jour de sécurité des dépôts des éditeurs s'installent seules, comme celles d'Ubuntu. Une nouvelle version
# majeure de Postgres, qu'apporteraient ses paquets génériques, ne s'installe pas seule.
MISES_A_JOUR = Path("/etc/apt/apt.conf.d/52deploiement")
REGLES_DES_MISES_A_JOUR = """// Écrit par l'outil de déploiement.
Unattended-Upgrade::Origins-Pattern {
  "origin=cloudsmith/caddy/stable";
  "origin=apt.postgresql.org";
  "origin=mise repository";
};
Unattended-Upgrade::Package-Blacklist {
  "^postgresql(-client|-contrib|-doc)?$";
};
"""
# Les timers de l'outil : leur nom, la sous-commande qu'ils jouent, ce qu'elle fait, et quand.
TIMERS = (
    ("sauvegarde", "sauvegarder", "La sauvegarde de chaque nuit des OS de la machine",
     "OnCalendar=*-*-* 02:00\nRandomizedDelaySec=2h\nPersistent=true"),
    ("surveillance", "surveiller", "Le signal de surveillance de la machine", "OnBootSec=2min\nOnUnitActiveSec=5min"),
)


def installer(cle: str | None) -> None:
    machine.exiger_root()
    verifier_le_code()
    for paquet in DEPOTS:
        if shutil.which(paquet) is None:
            installer_par_son_depot(paquet)
    # Postgres, par le dépôt du projet PostgreSQL : sa dernière version lit la copie d'une base de toute version plus
    # ancienne, si bien qu'un OS se restaure d'une machine à l'autre.
    if shutil.which("pg_lsclusters") is None or not Path(PGDG).exists():
        apt("install", "-y", "-q", "postgresql-common")
        subprocess.run(["/usr/share/postgresql-common/pgdg/apt.postgresql.org.sh", "-y"], check=True)
    if not list(Path("/etc/postgresql").glob("*/main")):
        apt("install", "-y", "-q", "postgresql")
    # restic, celui d'Ubuntu.
    if shutil.which("restic") is None:
        apt("install", "-y", "-q", "restic")
    if shutil.which("unattended-upgrade") is None:
        apt("install", "-y", "-q", "unattended-upgrades")
    machine.ecrire(MISES_A_JOUR, REGLES_DES_MISES_A_JOUR)
    if not machine.compte_existe(machine.COMPTE):
        # Le shell du compte joue la commande forcée de chaque clé ; aucune clé n'en a d'autre.
        machine.jouer(["useradd", "--system", "--user-group", "--no-create-home", "--home-dir", machine.DOSSIERS,
                       "--shell", "/bin/sh", machine.COMPTE])
    # Le dossier du compte et ses clés sont à root : une clé ne s'autorise que par un geste.
    for dossier in (machine.DOSSIERS, machine.CLES.parent, machine.REGLAGES, machine.CADDY):
        dossier.mkdir(mode=0o755, exist_ok=True)
        dossier.chmod(0o755)
    machine.CLES.touch(mode=0o644, exist_ok=True)
    # Chaque OS et chaque aperçu ont leurs dossiers, avec leurs droits ; chaque OS a sa clé de sauvegarde.
    for os_ in machine.tous_les_os():
        for instance in (Instance(os_), *machine.apercus(os_)):
            machine.preparer(instance)
        sauvegardes.tirer_la_cle(os_)
    poser_les_timers()
    # Le compte deploiement passe en root par ce seul programme, pour un geste ou une mise en service, que le
    # programme vérifie.
    regle = "".join(f"{machine.COMPTE} ALL=(root) NOPASSWD: {machine.PROGRAMME} {sous_commande} *\n"
                    for sous_commande in ("geste", "mettre-en-service", "suivre"))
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
        autoriser(cle)
    version = machine.jouer(["git", "-C", machine.CODE, "describe", "--always", "--dirty"]).stdout.strip()
    print(f"L'outil de déploiement est installé, à la version {version}. Les gestes : ssh deploiement@<machine> aide")


def poser_les_timers() -> None:
    """La sauvegarde de chaque nuit, et la surveillance toutes les cinq minutes."""
    for nom, commande, description, quand in TIMERS:
        unite = Path("/etc/systemd/system") / f"deploiement-{nom}"
        machine.ecrire(unite.with_suffix(".service"), f"""[Unit]
Description={description}
After=network-online.target postgresql.service
Wants=network-online.target

[Service]
Type=oneshot
ExecStart={machine.PROGRAMME} {commande}
""")
        machine.ecrire(unite.with_suffix(".timer"), f"""[Unit]
Description={description}

[Timer]
{quand}

[Install]
WantedBy=timers.target
""")
    machine.jouer(["systemctl", "daemon-reload"])
    for nom, *_ in TIMERS:
        machine.jouer(["systemctl", "enable", "-q", "--now", f"deploiement-{nom}.timer"])


def verifier_le_code() -> None:
    """Le compte deploiement passe root par le programme : son code n'est écrit que par root."""
    for chemin in (machine.CODE, *machine.CODE.rglob("*")):
        if chemin.is_symlink() or ".git" in chemin.relative_to(machine.CODE).parts:
            continue
        etat = chemin.stat()
        if etat.st_uid != 0 or etat.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            raise Refus(f"{chemin} doit appartenir à root, sans droit d'écriture pour d'autres.")


def apt(*arguments: str) -> None:
    subprocess.run(["apt-get", *arguments], check=True, env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"})


def installer_par_son_depot(paquet: str) -> None:
    """Un paquet, par le dépôt de son éditeur, signé de sa clé."""
    adresse_de_la_cle, ligne = DEPOTS[paquet]
    cle = f"/usr/share/keyrings/{paquet}-archive-keyring.gpg"
    gpg = subprocess.run(["curl", "-fsSL", adresse_de_la_cle], capture_output=True, check=True).stdout
    subprocess.run(["gpg", "--dearmor", "--yes", "-o", cle], input=gpg, check=True)
    arch = subprocess.run(["dpkg", "--print-architecture"], capture_output=True, text=True, check=True).stdout.strip()
    Path(f"/etc/apt/sources.list.d/{paquet}.list").write_text(ligne.format(cle=cle, arch=arch) + "\n")
    apt("update", "-q")
    apt("install", "-y", "-q", paquet)


def autoriser(cle: str) -> None:
    """Autorise une clé qui tient la machine ; elle remplace la ligne de la même clé."""
    texte = machine.CLES.read_text()
    toutes, _ = cles.autoriser(cles.lire(texte), None, ["tenir", cle])
    cles.enregistrer(texte, toutes)
    print("Cette clé tient la machine.")
