"""Ce qu'une clé peut demander. Chaque clé porte un niveau et une portée, écrits avec elle dans les clés du compte
deploiement : livrer ou tenir, pour un OS ou pour toute la machine.

- Livrer : pousser, ouvrir et fermer un aperçu, relancer, lire l'état et les erreurs.
- Tenir : tout le reste.
- Un geste sur la machine demande une clé qui vaut pour toute la machine. Seule une clé qui tient toute la machine crée
  un OS, règle les clés de la machine et pose sa surveillance.
"""

from deploiement import Refus

NIVEAUX = ("livrer", "tenir")
# Les gestes d'une clé qui livre ; une clé qui tient les joue tous.
QUI_LIVRENT = {"pousser", "apercu", "relancer", "etat", "erreurs"}
# Les gestes sur un OS que seule une clé qui tient la machine joue.
DE_LA_MACHINE = {"creer"}


def autoriser(niveau: str, portee: str | None, os_: str | None, geste: str) -> None:
    """Refuse le geste que la clé ne peut pas jouer. Une portée vide est celle de toute la machine ; un geste sans OS
    vise la machine."""
    if geste == "aide":
        return
    if os_ is None or geste in DE_LA_MACHINE:
        if portee or (niveau != "tenir" and (geste not in QUI_LIVRENT or geste in DE_LA_MACHINE)):
            qui = "vaut pour" if geste in QUI_LIVRENT and geste not in DE_LA_MACHINE else "tient"
            raise Refus(f"Geste refusé : {geste} demande une clé qui {qui} la machine.")
        return
    if portee and portee != os_:
        raise Refus(f"Geste refusé : cette clé ne vaut que pour l'OS {portee}.")
    if niveau != "tenir" and geste not in QUI_LIVRENT:
        raise Refus(f"Geste refusé : {geste} demande une clé qui tient l'OS.")
