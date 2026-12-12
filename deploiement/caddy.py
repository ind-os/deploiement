"""Les adresses d'un OS dans Caddy, qui porte HTTPS et prend le certificat de chaque domaine."""

from pathlib import Path


def configuration(os_: str, adresses: dict[str, str], servi: Path) -> str:
    """Le fichier Caddy d'un OS qui sert un dossier : chacune de ses adresses sert le dossier servi."""
    blocs = [f"# Les adresses de l'OS {os_}, écrites par l'outil de déploiement.\n"]
    for domaine in sorted(adresses.values()):
        blocs.append(f"{domaine} {{\n\troot * {servi}\n\tfile_server\n\tencode\n}}\n")
    return "\n".join(blocs)
