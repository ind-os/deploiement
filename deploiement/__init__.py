"""L'outil de déploiement : il reçoit un OS par git push, le met en service à ses adresses et le tient."""


class Refus(Exception):
    """Un geste refusé : son message dit pourquoi à qui l'a demandé."""
