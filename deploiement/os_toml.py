"""Le fichier de l'OS, os.toml, à la racine de son dépôt : ce qu'il dit du code de l'OS."""

import tomllib
from pathlib import Path, PurePosixPath

from deploiement import Refus

CLES = {"construire", "avant", "lancer", "servir", "demo", "dev", "base", "donnees", "adresses"}
# Ce que cette machine joue : un dossier servi tel quel.
PRISES_EN_CHARGE = {"servir"}


def lire(texte: str) -> dict:
    try:
        regles = tomllib.loads(texte)
    except tomllib.TOMLDecodeError as erreur:
        raise Refus(f"os.toml illisible : {erreur}") from None
    inconnues = sorted(set(regles) - CLES)
    if inconnues:
        raise Refus(f"os.toml : clé inconnue, {', '.join(inconnues)}. Les clés : {', '.join(sorted(CLES))}.")
    if ("lancer" in regles) == ("servir" in regles):
        raise Refus("os.toml dit lancer, la commande qui démarre l'OS, ou servir, le dossier servi tel quel.")
    autres = sorted(set(regles) - PRISES_EN_CHARGE)
    if autres:
        raise Refus(f"os.toml : cette machine sert un dossier, par servir, et ne joue pas {', '.join(autres)}.")
    return regles


def servir(regles: dict) -> PurePosixPath:
    """Le dossier servi, relatif à la racine du dépôt : « . » pour la racine."""
    dossier = regles["servir"]
    if not isinstance(dossier, str) or not dossier:
        raise Refus("os.toml : servir nomme un dossier du dépôt, « . » pour sa racine.")
    chemin = PurePosixPath(dossier)
    if chemin.is_absolute() or ".." in chemin.parts:
        raise Refus(f"os.toml : servir nomme un dossier du dépôt, pas {dossier!r}.")
    return chemin


def verifier_le_dossier(version: Path, chemin: PurePosixPath) -> Path:
    """Le dossier servi d'une version extraite : il existe, et lui et ses liens restent dans la version. Caddy suit
    les liens : un lien qui sortirait de la version servirait un fichier de la machine."""
    racine = version.resolve()
    dossier = (version / chemin).resolve()
    if not dossier.is_relative_to(racine) or not dossier.is_dir():
        raise Refus(f"os.toml : servir nomme {chemin}, qui n'est pas un dossier du dépôt.")
    for parent, dossiers, fichiers in (version / chemin).walk():
        for nom in dossiers + fichiers:
            element = parent / nom
            if element.is_symlink() and not element.resolve().is_relative_to(racine):
                raise Refus(f"Le lien {element.relative_to(version)} mène hors du dépôt : il ne se sert pas.")
    return dossier
