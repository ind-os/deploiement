"""Le fichier de l'OS, os.toml, à la racine de son dépôt : ce qu'il dit du code de l'OS. Tout y est facultatif, sauf
lancer ou servir :

  construire   la commande qui construit une version, dans son dossier
  avant        la commande jouée avant chaque démarrage, une fois l'ancienne version arrêtée
  lancer       la commande qui démarre l'OS ; il écoute sur $PORT
  servir       à la place de lancer : un dossier du dépôt servi tel quel, sans programme
  demo         la commande qui remplit la base vide d'un aperçu
  dev          la commande du développement, à chaud
  base         "postgres" : l'OS veut une base, nommée dans $DATABASE_URL
  donnees      un dossier gardé d'une version à l'autre
  adresses     le nom de chaque adresse d'un OS qui en a plusieurs
"""

import tomllib
from pathlib import Path, PurePosixPath

from deploiement import Refus, noms

COMMANDES = ("construire", "avant", "lancer", "demo", "dev")
CLES = {*COMMANDES, "servir", "base", "donnees", "adresses"}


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
    for cle in COMMANDES:
        if cle in regles and (not isinstance(regles[cle], str) or not regles[cle].strip()):
            raise Refus(f"os.toml : {cle} est une commande, entre guillemets.")
    if regles.get("base", "postgres") != "postgres":
        raise Refus('os.toml : base vaut "postgres", ou ne se dit pas.')
    for cle in ("servir", "donnees"):
        if cle in regles:
            regles[cle] = chemin(cle, regles[cle])
    if "donnees" in regles and regles["donnees"] == PurePosixPath("."):
        raise Refus("os.toml : donnees nomme un dossier dans le dépôt, pas sa racine.")
    adresses = regles.get("adresses", [])
    if not isinstance(adresses, list) or len(set(map(str, adresses))) != len(adresses):
        raise Refus('os.toml : adresses est une liste de noms, sans doublon : ["backoffice", "site"].')
    for nom in adresses:
        if not isinstance(nom, str) or not noms.NOM_ADRESSE.fullmatch(nom):
            raise Refus(f"os.toml : nom d'adresse illisible, {nom!r}. Attendu : des minuscules, des chiffres et des _.")
    return regles


def chemin(cle: str, valeur) -> PurePosixPath:
    """Un dossier du dépôt, relatif à sa racine : « . » pour la racine."""
    if not isinstance(valeur, str) or not valeur:
        raise Refus(f"os.toml : {cle} nomme un dossier du dépôt, « . » pour sa racine.")
    resultat = PurePosixPath(valeur)
    if resultat.is_absolute() or ".." in resultat.parts:
        raise Refus(f"os.toml : {cle} nomme un dossier du dépôt, pas {valeur!r}.")
    return resultat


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
