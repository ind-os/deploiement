"""Les adresses d'une instance dans Caddy, qui porte HTTPS et prend le certificat de chaque domaine."""

from pathlib import Path

from deploiement import machine
from deploiement.machine import Instance

COOKIE = "deploiement-a-chaud"


def configuration(nom: str, adresses: dict[str, str], servi: Path | None, port: int, cle: str | None = None) -> str:
    """Le fichier Caddy d'une instance : chacune de ses adresses sert son dossier servi, ou transmet chaque requête
    telle quelle à son port. Avec la clé d'un aperçu à chaud, Caddy ne transmet que la requête qui la porte : le lien
    ?cle=<clé> la pose dans un cookie de l'adresse et y renvoie, sans la clé ; sans le cookie, Caddy répond 403."""
    if servi is None:
        corps = f"\treverse_proxy 127.0.0.1:{port}\n"
    else:
        corps = f"\troot * {servi}\n\tfile_server\n\tencode\n"
    if cle:
        corps = (
            f"\t@cle query cle={cle}\n"
            "\troute @cle {\n"
            f'\t\theader Set-Cookie "{COOKIE}={cle}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=31536000"\n'
            "\t\turi query -cle\n"
            "\t\tredir {path}{?query} 302\n"
            "\t}\n"
            f"\t@sans_cle not header Cookie *{COOKIE}={cle}*\n"
            "\trespond @sans_cle 403\n"
        ) + corps
    blocs = [f"# Les adresses de {nom}, écrites par l'outil de déploiement.\n"]
    for domaine in sorted(adresses.values()):
        blocs.append(f"{domaine} {{\n{corps}}}\n")
    return "\n".join(blocs)


def cle_a_chaud(instance: Instance) -> str | None:
    """La clé d'un aperçu à chaud : sa présence dit qu'il tourne à chaud."""
    return machine.lire(instance.reglages / "a-chaud")


def appliquer(instance: Instance) -> None:
    """Écrit les adresses de l'instance dans Caddy, d'après ce qu'elle sert à cet instant, et recharge Caddy."""
    servi = instance.dossier / "servi"
    adresses = machine.adresses(instance)
    texte = configuration(instance.nom, adresses, servi if servi.is_symlink() else None, machine.port(instance),
                          cle_a_chaud(instance))
    machine.recharger_caddy(instance, texte if adresses else None)
