"""Les clés SSH du compte deploiement, une par personne ou par robot. Chacune porte, dans sa commande forcée, son niveau,
livrer ou tenir, et sa portée : toute la machine, ou un OS. Une clé qui tient a aussi un terminal, pour taper la
valeur d'un secret masquée.

  cle autoriser <niveau> <clé publique>          pour toute la machine
  <os> cle autoriser <niveau> <clé publique>     pour un OS
  cle lister, <os> cle lister
  cle retirer <empreinte>, <os> cle retirer <empreinte>

La machine garde toujours une clé qui la tient.
"""

import base64
import hashlib
import re
from dataclasses import dataclass

from deploiement import Refus, droits, machine, noms

LIGNE = re.compile(r'command="\S+ entree (?P<niveau>livrer|tenir)(?: (?P<os>[a-z0-9-]+))?",[a-z,]+ (?P<cle>.+)')


@dataclass
class Cle:
    niveau: str
    os: str | None
    cle: str

    @property
    def corps(self) -> str:
        return self.cle.split()[1]

    @property
    def empreinte(self) -> str:
        """L'empreinte que montre ssh-keygen -l : SHA256:… ."""
        condensat = hashlib.sha256(base64.b64decode(self.corps)).digest()
        return "SHA256:" + base64.b64encode(condensat).decode().rstrip("=")

    @property
    def commentaire(self) -> str:
        return " ".join(self.cle.split()[2:])

    def ligne(self) -> str:
        entree = " ".join(filter(None, (str(machine.PROGRAMME), "entree", self.niveau, self.os)))
        options = "restrict,pty" if self.niveau == "tenir" else "restrict"
        return f'command="{entree}",{options} {self.cle}'


def lire(texte: str) -> list[Cle]:
    """Les clés d'un fichier authorized_keys ; une ligne qui n'est pas de l'outil est ignorée."""
    cles = []
    for ligne in texte.splitlines():
        trouvee = LIGNE.fullmatch(ligne.strip())
        if trouvee:
            cles.append(Cle(trouvee["niveau"], trouvee["os"], trouvee["cle"]))
    return cles


def tient_la_machine(cles: list[Cle]) -> bool:
    return any(c.niveau == "tenir" and c.os is None for c in cles)


def autoriser(cles: list[Cle], os_: str | None, mots: list[str]) -> tuple[list[Cle], Cle]:
    """Ajoute une clé, ou change le niveau et la portée d'une clé déjà là. Pour un OS, une clé autorisée ailleurs ne
    change pas."""
    if len(mots) < 2 or mots[0] not in droits.NIVEAUX:
        raise Refus("Usage : [<os>] cle autoriser livrer|tenir <clé publique>")
    nouvelle = Cle(mots[0], os_, noms.cle_publique(" ".join(mots[1:])))
    deja = next((c for c in cles if c.corps == nouvelle.corps), None)
    if deja and os_ and deja.os != os_:
        raise Refus("Cette clé est déjà autorisée ailleurs sur la machine ; seule une clé qui tient la machine la change.")
    resultat = [c for c in cles if c.corps != nouvelle.corps] + [nouvelle]
    if not tient_la_machine(resultat):
        raise Refus("La machine garde toujours une clé qui la tient.")
    return resultat, nouvelle


def retirer(cles: list[Cle], os_: str | None, empreinte: str) -> list[Cle]:
    visee = next((c for c in cles if c.empreinte == empreinte and (os_ is None or c.os == os_)), None)
    if visee is None:
        raise Refus(f"Aucune clé {empreinte}" + (f" pour l'OS {os_}." if os_ else " sur la machine."))
    resultat = [c for c in cles if c is not visee]
    if not tient_la_machine(resultat):
        raise Refus("La machine garde toujours une clé qui la tient : celle-ci est la dernière.")
    return resultat


def dire(cle: Cle) -> str:
    return f"{cle.empreinte}  {cle.niveau:<6}  {cle.os or 'machine':<12}  {cle.commentaire}"


def jouer(os_: str | None, mots: list[str]) -> None:
    """En root : un geste sur les clés, pour la machine ou pour un OS."""
    texte = machine.CLES.read_text()
    cles = lire(texte)
    match mots:
        case ["lister"]:
            for cle in cles:
                if os_ is None or cle.os == os_:
                    print(dire(cle))
            return
        case ["autoriser", *reste]:
            cles, nouvelle = autoriser(cles, os_, reste)
            message = f"La clé {nouvelle.empreinte} {'tient' if nouvelle.niveau == 'tenir' else 'livre'} " + (
                f"l'OS {os_}." if os_ else "pour toute la machine.")
        case ["retirer", empreinte]:
            cles = retirer(cles, os_, empreinte)
            message = f"La clé {empreinte} est retirée."
        case _:
            raise Refus("Usage : [<os>] cle autoriser livrer|tenir <clé publique> | cle lister | cle retirer <empreinte>")
    enregistrer(texte, cles)
    print(message)


def retirer_l_os(os_: str) -> None:
    """Retire les clés qui ne valent que pour un OS qu'on efface."""
    texte = machine.CLES.read_text()
    enregistrer(texte, [c for c in lire(texte) if c.os != os_])


def enregistrer(avant: str, cles: list[Cle]) -> None:
    """Écrit les clés ; les lignes qui ne sont pas de l'outil restent telles quelles."""
    autres = [ligne for ligne in avant.splitlines() if ligne.strip() and not LIGNE.fullmatch(ligne.strip())]
    machine.ecrire(machine.CLES, "".join(f"{ligne}\n" for ligne in [*autres, *(c.ligne() for c in cles)]))
