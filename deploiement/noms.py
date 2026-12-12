"""Les noms venus d'un geste ou d'un dépôt, validés avant de servir."""

import re

from deploiement import Refus

# Un nom d'OS sert de nom de compte Unix, préfixé de os-, et de nom de dossier : 28 caractères au plus.
NOM_OS = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
NOM_ADRESSE = re.compile(r"[a-z][a-z0-9_]*")
ETIQUETTE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
NOM_SECRET = re.compile(r"[A-Z_][A-Z0-9_]*")
# Les noms que l'outil donne lui-même à l'OS, dans son environnement.
DONNES_PAR_L_OUTIL = {"PORT", "DATABASE_URL", "ADDRESSES", "HOME", "USER", "LOGNAME", "PATH", "LANG", "SHELL"}
CLE_PUBLIQUE = re.compile(
    r"(?:ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(?:256|384|521)|sk-ssh-ed25519@openssh\.com"
    r"|sk-ecdsa-sha2-nistp256@openssh\.com) [A-Za-z0-9+/]+={0,2}(?: [A-Za-z0-9@._ -]*)?"
)


# Les mots qu'une demande prend pour des gestes de la machine, et non pour un OS.
GESTES_DE_LA_MACHINE = {"aide", "cle", "etat", "surveillance"}
# Un dépôt restic dans un bucket S3 : s3:https://<hôte>/<bucket>[/<chemin>].
DEPOT_S3 = re.compile(r"s3:https://[a-z0-9.-]+(?::[0-9]+)?/[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*")
URL = re.compile(r"https://[a-z0-9.-]+(?::[0-9]+)?(?:/[A-Za-z0-9._~%/-]*)?")
ACCES = re.compile(r"[\x21-\x7e]{1,200}")
INSTANTANE = re.compile(r"latest|[0-9a-f]{8,64}")
# Un nom de branche, tel que Git le permet dans une ref, sans espace ni caractère de contrôle.
BRANCHE = re.compile(r"[A-Za-z0-9._/-]{1,200}")


def nom_os(texte: str) -> str:
    if len(texte) > 28 or not NOM_OS.fullmatch(texte):
        raise Refus(f"Nom d'OS illisible : {texte!r}. Attendu : des minuscules, des chiffres et des tirets, 28 au plus.")
    if texte in GESTES_DE_LA_MACHINE:
        raise Refus(f"{texte} est un geste de la machine : il ne nomme pas un OS.")
    return texte


def branche(texte: str) -> str:
    if not BRANCHE.fullmatch(texte) or ".." in texte or texte.startswith(("-", "/")) or texte.endswith((".lock", "/")):
        raise Refus(f"Nom de branche illisible : {texte!r}.")
    return texte


def slug(branche_: str) -> str:
    """Le nom d'aperçu d'une branche, qui sert dans son adresse : en minuscules, tout autre caractère qu'une lettre ou
    un chiffre devient un tiret. claude/ajout-agenda donne claude-ajout-agenda."""
    resultat = re.sub(r"[^a-z0-9]+", "-", branche(branche_).lower()).strip("-")
    if not resultat:
        raise Refus(f"La branche {branche_} ne donne aucun nom d'aperçu.")
    return resultat


def apercu(texte: str) -> str:
    """Le nom d'un aperçu, tel que slug le donne."""
    if len(texte) > 63 or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", texte):
        raise Refus(f"Nom d'aperçu illisible : {texte!r}.")
    return texte


def domaine(texte: str) -> str:
    etiquettes = texte.split(".")
    if len(texte) > 253 or len(etiquettes) < 2 or not all(ETIQUETTE.fullmatch(e) for e in etiquettes):
        raise Refus(f"Domaine illisible : {texte!r}. Attendu : monos.exemple.ch, en minuscules.")
    return texte


def adresse(texte: str) -> tuple[str, str]:
    """[<nom>=]<domaine> : le nom de l'adresse, vide pour l'adresse d'un OS qui n'en nomme pas, et son domaine."""
    nom, egal, dom = texte.rpartition("=")
    if egal and not NOM_ADRESSE.fullmatch(nom):
        raise Refus(f"Nom d'adresse illisible : {nom!r}. Attendu : des minuscules, des chiffres et des _.")
    return nom, domaine(dom)


def commit(texte: str) -> str:
    if not COMMIT.fullmatch(texte):
        raise Refus(f"Commit illisible : {texte!r}.")
    return texte


def secret(texte: str) -> str:
    if len(texte) > 64 or not NOM_SECRET.fullmatch(texte):
        raise Refus(f"Nom de secret illisible : {texte!r}. Attendu : des majuscules, des chiffres et des _, SMTP_HOTE.")
    if texte in DONNES_PAR_L_OUTIL or texte.startswith("MISE_"):
        raise Refus(f"{texte} est donné par l'outil de déploiement : il ne se pose pas.")
    return texte


def cle_publique(texte: str) -> str:
    texte = texte.strip()
    if not CLE_PUBLIQUE.fullmatch(texte):
        raise Refus("Clé illisible. Attendu : une clé publique SSH sur une ligne, ssh-ed25519 AAAA… commentaire.")
    return texte


def depot_s3(texte: str) -> str:
    if not DEPOT_S3.fullmatch(texte):
        raise Refus(f"Dépôt illisible : {texte!r}. Attendu : s3:https://<hôte>/<bucket>/<chemin>.")
    return texte


def url(texte: str) -> str:
    if not URL.fullmatch(texte):
        raise Refus("Adresse illisible. Attendu : https://<hôte>/<chemin>.")
    return texte


def acces(texte: str) -> str:
    """Un identifiant ou un secret d'accès : des caractères imprimables, sans espace."""
    if not ACCES.fullmatch(texte):
        raise Refus("Accès illisible : des caractères imprimables, sans espace, sur une ligne.")
    return texte


def instantane(texte: str) -> str:
    if not INSTANTANE.fullmatch(texte):
        raise Refus(f"Instantané illisible : {texte!r}. Attendu : son identifiant, que sauvegarde lister donne.")
    return texte
