"""Tests du point 2 de la feuille de route (04/12/2026) :
- adresse IP de l'opérateur dans le journal d'audit (CDC §8),
  posée par le middleware (contextvar) et lue centralisée dans
  AuditRepository.create -- les lignes historiques restent sans IP ;
- filtrage par plage de dates CÔTÉ SERVEUR (page /audit et API /audit/),
  le filtrage client côté 100 premières lignes étant insuffisant.

La base de test est la SQLite en mémoire de conftest.py -- rien ne
touche data/database.sqlite.
"""
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditAction, AuditLogCreate, AuditLogDB
from app.repositories.audit import AuditRepository
from app.routes.audit import parser_plage_dates
from app.security.client_ip import set_client_ip
from tests.conftest import register_and_login


def _creer_utilisateur_pour_audit(admin_client: TestClient, username: str) -> int:
    """Crée un utilisateur et révoque son accès -- action auditée
    (table 'users', champ 'is_active'), déclenchée par l'admin. Renvoie
    l'id de l'utilisateur. Le révocation sert de geste audité simple :
    contrairement au changement de rôle (PATCH /users/{id}/role), elle
    est bien tracée dans le journal d'audit."""
    resp = admin_client.post("/auth/register", json={
        "username": username, "email": f"{username}@example.com",
        "password": "testpass123", "full_name": username,
    })
    assert resp.status_code == 200, resp.text
    users = admin_client.get("/users/").json()
    uid = next(u["id"] for u in users if u["username"] == username)
    resp = admin_client.patch(f"/users/{uid}/acces", json={"actif": False})
    assert resp.status_code == 200, resp.text
    return uid


def _dernière_entrée_users(admin_client: TestClient):
    logs = admin_client.get("/audit/", params={"limit": 100}).json()
    entrées = [l for l in logs if l["table_modifiee"] == "users" and l["champ_modifie"] == "is_active"]
    assert entrées, "la révocation d'accès doit être auditée"
    return entrées[0]


# --- Adresse IP : plomberie contextvar --------------------------------------

def test_audit_recoit_l_ip_du_contexte(db_session):
    """AuditRepository.create lit l'IP du contexte : le point d'appel
    n'a rien à renseigner."""
    set_client_ip("10.0.0.42")
    try:
        log = AuditRepository(db_session).create(AuditLogCreate(
            utilisateur="testip", action="CREATE", table_modifiee="users",
            valeur_apres="création test",
        ))
    finally:
        set_client_ip(None)  # ne pas laisser le contexte pollué pour la suite
    assert log.ip_address == "10.0.0.42"


def test_audit_hors_requete_http_a_ip_nulle(db_session):
    """Hors requête HTTP (scripts, tests), la variable vaut None : l'IP
    reste simplement vide, sans erreur."""
    set_client_ip(None)  # garantit l'état initial, quelle que soit la suite
    log = AuditRepository(db_session).create(AuditLogCreate(
        utilisateur="script", action="IMPORT", table_modifiee="sources",
    ))
    assert log.ip_address is None


# --- Adresse IP : bout en bout via HTTP -------------------------------------

def test_entrées_audit_via_http_portent_l_ip(admin_client):
    """Une action auditée faite via HTTP enregistre l'adresse IP de la
    connexion (TestClient => 'testclient'), sans qu'aucun point d'appel
    n'ait à la transmettre."""
    _creer_utilisateur_pour_audit(admin_client, "ipuser1")
    assert _dernière_entrée_users(admin_client)["ip_address"] == "testclient"


def test_ip_vient_de_x_forwarded_for_si_present(admin_client):
    """Devant un proxy, X-Forwarded-For fait foi (première valeur de la
    liste)."""
    resp = admin_client.post("/auth/register", json={
        "username": "ipuser2", "email": "ipuser2@example.com",
        "password": "testpass123", "full_name": "IP User 2",
    })
    assert resp.status_code == 200, resp.text
    users = admin_client.get("/users/").json()
    uid = next(u["id"] for u in users if u["username"] == "ipuser2")
    resp = admin_client.patch(
        f"/users/{uid}/acces", json={"actif": False},
        headers={"x-forwarded-for": "203.0.113.7, 10.0.0.1"},
    )
    assert resp.status_code == 200, resp.text
    assert _dernière_entrée_users(admin_client)["ip_address"] == "203.0.113.7"


def test_page_audit_affiche_la_colonne_ip(admin_client):
    _creer_utilisateur_pour_audit(admin_client, "ipuser3")
    resp = admin_client.get("/audit")
    assert resp.status_code == 200
    assert ">IP<" in resp.text  # en-tête de colonne
    assert "testclient" in resp.text  # IP de la connexion TestClient


# --- Filtrage par plage de dates : parseur partagé ---------------------------

def test_parser_plage_dates_calage_jour_entier():
    d, f = parser_plage_dates("2026-12-01", "2026-12-03")
    assert d == datetime(2026, 12, 1, 0, 0, 0)
    assert f == datetime(2026, 12, 3, 23, 59, 59, 999999)


def test_parser_plage_dates_vide():
    assert parser_plage_dates(None, None) == (None, None)
    assert parser_plage_dates("", "") == (None, None)
    # une borne seule est possible
    d, f = parser_plage_dates(None, "2026-12-31")
    assert d is None and f == datetime(2026, 12, 31, 23, 59, 59, 999999)


def test_parser_plage_dates_invalide_refusee():
    with pytest.raises(HTTPException) as e:
        parser_plage_dates("04/12/2026", None)  # format français, pas ISO
    assert e.value.status_code == 400
    with pytest.raises(HTTPException):
        parser_plage_dates(None, "2026-13-40")  # mois/jour impossibles


# --- Filtrage par plage de dates : repository --------------------------------

def test_get_all_filtre_par_plage_avec_bornes_incluses(db_session):
    db_session.add_all([
        AuditLogDB(utilisateur="t", action=AuditAction.CREATE, table_modifiee="users",
                   valeur_apres="janvier", timestamp=datetime(2026, 1, 1, 8, 0)),
        AuditLogDB(utilisateur="t", action=AuditAction.CREATE, table_modifiee="users",
                   valeur_apres="juin", timestamp=datetime(2026, 6, 15, 9, 30)),
        AuditLogDB(utilisateur="t", action=AuditAction.CREATE, table_modifiee="users",
                   valeur_apres="fin juin 23h59", timestamp=datetime(2026, 6, 30, 23, 59, 59, 500000)),
        AuditLogDB(utilisateur="t", action=AuditAction.CREATE, table_modifiee="users",
                   valeur_apres="decembre", timestamp=datetime(2026, 12, 10, 17, 0)),
    ])
    db_session.commit()
    debut, fin = parser_plage_dates("2026-06-01", "2026-06-30")
    logs = AuditRepository(db_session).get_all(debut=debut, fin=fin)
    # bornes incluses : le 01/06 00:00:00 et le 30/06 23:59:59.5 sont dedans
    assert [l.valeur_apres for l in logs] == ["fin juin 23h59", "juin"]


def test_get_all_sans_plage_toujours_tout(db_session):
    db_session.add_all([
        AuditLogDB(utilisateur="t", action=AuditAction.CREATE, table_modifiee="users",
                   valeur_apres="a", timestamp=datetime(2026, 1, 1)),
        AuditLogDB(utilisateur="t", action=AuditAction.CREATE, table_modifiee="users",
                   valeur_apres="b", timestamp=datetime(2026, 2, 1)),
    ])
    db_session.commit()
    logs = AuditRepository(db_session).get_all()
    assert len(logs) == 2


# --- Filtrage par plage de dates : API ---------------------------------------

def test_api_audit_filtre_par_plage(client, admin_client, db_session):
    db_session.add_all([
        AuditLogDB(utilisateur="anc", action=AuditAction.CREATE, table_modifiee="users",
                   timestamp=datetime(2026, 1, 5)),
        AuditLogDB(utilisateur="rec", action=AuditAction.CREATE, table_modifiee="users",
                   timestamp=datetime(2026, 12, 2)),
    ])
    db_session.commit()
    resp = admin_client.get("/audit/", params={"debut": "2026-11-01", "fin": "2026-12-31"})
    assert resp.status_code == 200
    assert [l["utilisateur"] for l in resp.json()] == ["rec"]
    # plage plus large : les deux
    resp = admin_client.get("/audit/", params={"debut": "2026-01-01"})
    assert resp.status_code == 200
    assert {l["utilisateur"] for l in resp.json()} == {"anc", "rec"}


def test_api_audit_date_invalide_refusee(client, admin_client):
    resp = admin_client.get("/audit/", params={"debut": "12/01/2026"})
    assert resp.status_code == 400


def test_page_audit_plage_et_reinitialisation(client, admin_client):
    # plage appliquée : l'URL garde les bornes dans les champs du formulaire
    resp = admin_client.get("/audit", params={"debut": "2026-12-01", "fin": "2026-12-31"})
    assert resp.status_code == 200
    assert 'name="debut" value="2026-12-01"' in resp.text
    assert 'name="fin" value="2026-12-31"' in resp.text
    # lien de réinitialisation de la plage (le bouton « Réinitialiser » du
    # panneau de filtres existe toujours -- on cible le lien du formulaire)
    assert 'href="/audit" style="font-size:0.85rem;"' in resp.text
    # sans plage : champs vides, pas de lien de réinitialisation
    resp = admin_client.get("/audit")
    assert resp.status_code == 200
    assert 'name="debut" value=""' in resp.text
    assert 'href="/audit" style="font-size:0.85rem;"' not in resp.text
