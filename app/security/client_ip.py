"""Adresse IP du client en cours de requête, partagée avec le
répertoire d'audit via une variable de contexte (contextvar) -- ajouté le
04/12/2026 (point 2 de la feuille de route, lacune du CDC §8).

Pourquoi un contextvar et pas un paramètre passé à chaque appel :
l'audit est créé depuis une quinzaine de points d'appel différents
(sources, radionucléides, consommations, mouvements, lieux,
utilisateurs, imports...), et il ne doit jamais être oublié d'un
d'entre eux. Le middleware de `app/main.py` pose l'IP une fois par
requête, et `AuditRepository.create()` la lit une seule fois : chaque
nouvelle action auditée l'obtient automatiquement, sans modifier les
points d'appel.

Hors d'une requête HTTP (scripts, tâches), la variable vaut None :
l'IP reste alors simplement vide dans l'audit.
"""
from contextvars import ContextVar
from typing import Optional

client_ip_var: ContextVar[Optional[str]] = ContextVar("client_ip", default=None)


def set_client_ip(ip: Optional[str]) -> None:
    client_ip_var.set(ip)


def get_client_ip() -> Optional[str]:
    return client_ip_var.get()
