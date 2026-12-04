"""Tests du script de vérification d'intégrité de la base
(app/scripts/verifier_integrite_base.py) -- ajoutés le 04/12/2026
(point 3 de la feuille de route : SQLite sur part réseau SMB, risque de
corruption à surveiller).

Même patron que test_sauvegarde.py : le VRAI script est copié dans une
installation simulée dans tmp_path, puis exécuté en subprocess
`python -m app.scripts.<module>` avec cwd = cette installation. Le
script calcule sa cible à partir de son propre emplacement (__file__),
donc il opère toujours sur l'installation simulée, jamais sur la vraie
base du projet.
"""
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

_RACINE = Path(__file__).resolve().parent.parent
_SCRIPT = _RACINE / "app" / "scripts" / "verifier_integrite_base.py"


def _creer_bdd(chemin: Path, nb_sources: int = 3) -> None:
    connexion = sqlite3.connect(chemin)
    connexion.execute("CREATE TABLE sources (id INTEGER PRIMARY KEY, identifiant TEXT)")
    connexion.execute("CREATE TABLE audit (id INTEGER PRIMARY KEY, action TEXT)")
    for i in range(1, nb_sources + 1):
        connexion.execute("INSERT INTO sources (identifiant) VALUES (?)", (f"SRC-{i}",))
    connexion.commit()
    connexion.close()


def _installer(install: Path) -> Path:
    (install / "app" / "scripts").mkdir(parents=True)
    (install / "data").mkdir(parents=True)
    _creer_bdd(install / "data" / "database.sqlite")
    return install


def _lancer(install: Path, *args: str) -> subprocess.CompletedProcess:
    shutil.copy2(_SCRIPT, install / "app" / "scripts" / "verifier_integrite_base.py")
    return subprocess.run(
        [sys.executable, "-m", "app.scripts.verifier_integrite_base", *args],
        cwd=install,
        capture_output=True,
        text=True,
    )


# --- base saine --------------------------------------------------------------

def test_base_saine_code_0(tmp_path):
    install = _installer(tmp_path / "install")
    resultat = _lancer(install)
    assert resultat.returncode == 0, resultat.stdout + resultat.stderr
    assert "Intégrité (PRAGMA integrity_check) : OK" in resultat.stdout
    assert "Terminé. La base est saine." in resultat.stdout
    # repères affichés
    assert "Taille du fichier" in resultat.stdout
    assert "Nombre de tables : 2" in resultat.stdout


def test_rapide_utilise_quick_check(tmp_path):
    install = _installer(tmp_path / "install")
    resultat = _lancer(install, "--rapide")
    assert resultat.returncode == 0, resultat.stdout + resultat.stderr
    assert "PRAGMA quick_check" in resultat.stdout
    assert "OK" in resultat.stdout


def test_verification_ne_modifie_rien(tmp_path):
    """Le fichier est ouvert strictement en lecture seule : aucune
    différence d'octet après vérification (et aucun fichier journal
    créé à côté)."""
    install = _installer(tmp_path / "install")
    bdd = install / "data" / "database.sqlite"
    avant = bdd.read_bytes()
    resultat = _lancer(install)
    assert resultat.returncode == 0, resultat.stdout + resultat.stderr
    assert bdd.read_bytes() == avant
    assert not (bdd.parent / (bdd.name + "-journal")).exists()


# --- base corrompue ------------------------------------------------------------

def test_base_tronquee_detectee(tmp_path):
    install = _installer(tmp_path / "install")
    bdd = install / "data" / "database.sqlite"
    octets = bdd.read_bytes()
    bdd.write_bytes(octets[: len(octets) // 2])  # troncature à mi-fichier
    resultat = _lancer(install)
    assert resultat.returncode == 1
    assert "n'est PAS saine" in resultat.stderr


def test_fichier_pas_une_base_detectee(tmp_path):
    install = _installer(tmp_path / "install")
    bdd = install / "data" / "database.sqlite"
    bdd.write_text("ceci n'est pas une base sqlite, juste du texte")
    resultat = _lancer(install)
    assert resultat.returncode == 1
    assert "n'est PAS saine" in resultat.stderr
    assert "file is not a database" in resultat.stderr


# --- --fichier (vérification d'un backup) -------------------------------------

def test_fichier_backup_sain(tmp_path):
    install = _installer(tmp_path / "install")
    backups = install / "data" / "backups"
    backups.mkdir()
    backup = backups / "database-sauvegarde-20261204-060000.sqlite"
    shutil.copy2(install / "data" / "database.sqlite", backup)
    resultat = _lancer(install, "--fichier", str(backup))
    assert resultat.returncode == 0, resultat.stdout + resultat.stderr
    assert "OK" in resultat.stdout


def test_fichier_manquant_code_2(tmp_path):
    install = _installer(tmp_path / "install")
    resultat = _lancer(install, "--fichier", "data/backups/inexistant.sqlite")
    assert resultat.returncode == 2
    assert "n'existe pas" in resultat.stderr


# --- journal abandonné ----------------------------------------------------------

def test_journal_abandone_signale_sans_echec(tmp_path):
    """Un fichier -journal à côté de la base est signalé (ATTENTION sur
    stderr) mais n'échoue pas la vérification : si l'application est en
    cours d'exécution, c'est parfaitement normal."""
    install = _installer(tmp_path / "install")
    bdd = install / "data" / "database.sqlite"
    (bdd.parent / (bdd.name + "-journal")).write_bytes(b"")
    resultat = _lancer(install)
    assert resultat.returncode == 0, resultat.stdout + resultat.stderr
    assert "ATTENTION" in resultat.stderr
    assert "-journal" in resultat.stderr
    assert "Terminé. La base est saine." in resultat.stdout
