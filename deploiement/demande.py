"""Ce qu'une connexion SSH demande, lu dans la commande que le client envoie :
  aide, ou rien                       les gestes
  cle|etat|surveillance <mot>…       un geste sur la machine
  <os> <geste> [<mot>…]               un geste sur un OS
  git-receive-pack '<os>'             un push : git push deploiement@<machine>:<os> main
"""

import shlex
from dataclasses import dataclass, field

from deploiement import Refus, noms


@dataclass
class Demande:
    geste: str
    os: str | None = None
    mots: list[str] = field(default_factory=list)


def lire(commande: str) -> Demande:
    try:
        mots = shlex.split(commande)
    except ValueError:
        raise Refus("Demande illisible.") from None
    if not mots or mots == ["aide"]:
        return Demande("aide")
    if mots[0] in noms.GESTES_DE_LA_MACHINE:
        return Demande(mots[0], None, mots[1:])
    if mots[0] == "git-receive-pack" and len(mots) == 2:
        chemin = mots[1].strip("/").removesuffix(".git")
        return Demande("pousser", noms.nom_os(chemin))
    if len(mots) >= 2 and not mots[0].startswith("git-"):
        return Demande(mots[1], noms.nom_os(mots[0]), mots[2:])
    raise Refus(f"Demande inconnue : {commande}. Les gestes : ssh deploiement@<machine> aide")
