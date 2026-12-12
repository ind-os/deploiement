"""Les adresses d'un OS dans Caddy, qui porte HTTPS et prend le certificat de chaque domaine."""

from pathlib import Path

from deploiement import machine


def configuration(os_: str, adresses: dict[str, str], servi: Path | None, port: int) -> str:
    """Le fichier Caddy d'un OS : chacune de ses adresses sert son dossier servi, ou, pour un OS qui se lance,
    transmet chaque requête telle quelle à son port."""
    if servi is None:
        corps = f"\treverse_proxy 127.0.0.1:{port}\n"
    else:
        corps = f"\troot * {servi}\n\tfile_server\n\tencode\n"
    blocs = [f"# Les adresses de l'OS {os_}, écrites par l'outil de déploiement.\n"]
    for domaine in sorted(adresses.values()):
        blocs.append(f"{domaine} {{\n{corps}}}\n")
    return "\n".join(blocs)


def appliquer(os_: str) -> None:
    """Écrit les adresses de l'OS dans Caddy, d'après ce qu'il sert à cet instant, et recharge Caddy."""
    servi = machine.dossier(os_) / "servi"
    texte = configuration(os_, machine.lire_adresses(os_), servi if servi.is_symlink() else None, machine.port(os_))
    machine.recharger_caddy(os_, texte)
