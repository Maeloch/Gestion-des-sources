"""Tests des scripts de sauvegarde et de restauration de la base de
données (app/scripts/sauvegarder_base.py, app/scripts/restaurer_sauvegarde.py)
-- ajoutés le 04/12/2026 (feuille de route « backup périodique +
restauration », dont la procédure d'équipe est dans SAUVEGARDE_RESTORE.md).

Même patron que test_appliquer_version.py : les VRAIS scripts sont copiés
dans une installation simulée dans tmp_path, puis exécutés en subprocess
`python -m app.scripts.<module>` avec cwd = cette installation. Les
scripts calculent leur cible à partir de leur propre emplacement
(__file__), donc ils opèrent toujours sur l'installation simulée, jamais
sur la vraie base du projet.
"""
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

_RACINE = Path(__file__).resolve().parent.parent
_SCRIPTS = {
    "sauvegarder_base": _RACINE / "app" / "scripts" / "sauvegarder_base.py",
    "restaurer_sauvegarde": _RACINE / "app" / "scripts" / "restaurer_sauvegarde.py",
}


def _creer_bdd(chemin: Path, nb_sources: int = 3) -> None:
    """Une vraie base SQLite de test (tables sources + audit, quelques
    lignes) -- les scripts testés font de vrais PRAGMA integrity_check."""
    connexion = sqlite3.connect(chemin)
    connexion.execute("CREATE TABLE sources (id INTEGER PRIMARY KEY, identifiant TEXT)")
    connexion.execute("CREATE TABLE audit (id INTEGER PRIMARY KEY, action TEXT)")
    for i in range(1, nb_sources + 1):
        connexion.execute("INSERT INTO sources (identifiant) VALUES (?)", (f"SRC-{i}",))
    connexion.commit()
    connexion.close()


def _installer(install: Path, nb_sources: int = 3, backups=()) -> Path:
    """Installation simulée : app/main.py + data/database.sqlite (vraie
    base) + data/backups/ avec les fichiers indiqués (fichiers texte
    factices, sauf mention contraire -- suffisant pour la plupart des
    tests, seul le contenu ne compte pas, c'est le comportement)."""
    (install / "app" / "scripts").mkdir(parents=True)
    (install / "data").mkdir(parents=True)
    (install / "app" / "main.py").write_text("# installation de test")
    _creer_bdd(install / "data" / "database.sqlite", nb_sources)
    dossiers = install / "data" / "backups"
    dossiers.mkdir()
    for nom in backups:
        (dossiers / nom).write_text("fichier factice (pas une base sqlite)")
    return install


def _lancer(install: Path, module: str, *args: str) -> subprocess.CompletedProcess:
    """Copie les vrais scripts dans l'installation simulée, puis lance le
    module demandé en subprocess avec cwd = l'installation."""
    for nom, chemin in _SCRIPTS.items():
        shutil.copy2(chemin, install / "app" / "scripts" / f"{nom}.py")
    return subprocess.run(
        [sys.executable, "-m", f"app.scripts.{module}", *args],
        cwd=install,
        capture_output=True,
        text=True,
    )


def _nb_sources(install: Path) -> int:
    connexion = sqlite3.connect(install / "data" / "database.sqlite")
    try:
        return connexion.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
    finally:
        connexion.close()


def _sauvegardes(install: Path) -> list:
    return sorted(
        f.name for f in (install / "data" / "backups").glob("database-sauvegarde-*.sqlite")
    )


# --- sauvegarder_base ----------------------------------------------------


def test_backup_cree_et_verifie(tmp_path):
    install = _installer(tmp_path / "install")
    resultat = _lancer(install, "sauvegarder_base")
    assert resultat.returncode == 0, resultat.stdout + resultat.stderr

    noms = _sauvegardes(install)
    assert len(noms) == 1
    assert "OK" in resultat.stdout
    # Le backup est une vraie base sqlite au contenu identique à la base
    # courante au moment de la copie.
    assert _nb_sources(install) == 3
    connexion = sqlite3.connect(install / "data" / "backups" / noms[0])
    try:
        assert connexion.execute("SELECT COUNT(*) FROM sources").fetchone()[0] == 3
    finally:
        connexion.close()


def test_retention_conserve_seuls_les_plus_recentes(tmp_path):
    install = _installer(
        tmp_path / "install",
        backups=(
            "database-sauvegarde-20260101-000001.sqlite",
            "database-sauvegarde-20260101-000002.sqlite",
            "database-sauvegarde-20260101-000003.sqlite",
            "database-avant-maj-20200101-000000.sqlite",
        ),
    )
    avant_maj = install / "data" / "backups" / "database-avant-maj-20200101-000000.sqlite"

    resultat = _lancer(install, "sauvegarder_base", "--retenir", "2")
    assert resultat.returncode == 0, resultat.stdout + resultat.stderr

    # 3 anciennes + 1 créée maintenant = 4 ; on en garde 2 (la nouvelle,
    # la plus récente, et la 000003) ; les 2 plus anciennes sont
    # supprimées ; le backup avant-maj est JAMAIS touché.
    restants = _sauvegardes(install)
    assert len(restants) == 2
    assert "database-sauvegarde-20260101-000003.sqlite" in restants
    assert restants[-1].startswith("database-sauvegarde-2026")
    assert avant_maj.exists()


def test_sans_retention_rien_n_est_supprime(tmp_path):
    install = _installer(
        tmp_path / "install",
        backups=(
            "database-sauvegarde-20260101-000001.sqlite",
            "database-sauvegarde-20260101-000002.sqlite",
        ),
    )
    resultat = _lancer(install, "sauvegarder_base")
    assert resultat.returncode == 0, resultat.stdout + resultat.stderr
    # Les 2 existantes + la nouvelle, aucune suppression.
    assert len(_sauvegardes(install)) == 3


# --- restaurer_sauvegarde -------------------------------------------------


def test_lister_ne_modifie_rien(tmp_path):
    install = _installer(
        tmp_path / "install",
        backups=(
            "database-sauvegarde-20260101-000001.sqlite",
            "database-avant-maj-20260102-000000.sqlite",
        ),
    )
    bdd_avant = (install / "data" / "database.sqlite").read_bytes()
    resultat = _lancer(install, "restaurer_sauvegarde", "--lister")
    assert resultat.returncode == 0, resultat.stdout + resultat.stderr
    assert "database-sauvegarde-20260101-000001.sqlite" in resultat.stdout
    assert "database-avant-maj-20260102-000000.sqlite" in resultat.stdout
    assert (install / "data" / "database.sqlite").read_bytes() == bdd_avant


def test_sans_mode_explicite_rien_n_est_fait(tmp_path):
    install = _installer(tmp_path / "install")
    bdd_avant = (install / "data" / "database.sqlite").read_bytes()
    resultat = _lancer(install, "restaurer_sauvegarde")
    assert resultat.returncode == 1
    assert "usage" in resultat.stdout.lower()
    assert (install / "data" / "database.sqlite").read_bytes() == bdd_avant


def test_restaurer_dernier_retourne_a_l_etat_du_backup(tmp_path):
    install = _installer(tmp_path / "install")
    bdd = install / "data" / "database.sqlite"
    backup = install / "data" / "backups" / "database-sauvegarde-20260101-000001.sqlite"
    shutil.copy2(bdd, backup)  # backup VRAI (base sqlite complète)
    # Une 4e source a été ajoutée APRÈS le backup : la restauration doit
    # la faire disparaître.
    connexion = sqlite3.connect(bdd)
    connexion.execute("INSERT INTO sources (identifiant) VALUES ('SRC-4')")
    connexion.commit()
    connexion.close()
    assert _nb_sources(install) == 4

    resultat = _lancer(install, "restaurer_sauvegarde", "--dernier")
    assert resultat.returncode == 0, resultat.stdout + resultat.stderr

    assert _nb_sources(install) == 3  # retour à l'état du backup
    # Le filet de sécurité a été créé, et il contient l'état d'avant
    # restauration (4 sources) -- c'est la garantie contre la
    # restauration qui se révélait mauvaise.
    filets = list((install / "data" / "backups").glob("database-avant-restauration-*.sqlite"))
    assert len(filets) == 1
    connexion = sqlite3.connect(filets[0])
    try:
        assert connexion.execute("SELECT COUNT(*) FROM sources").fetchone()[0] == 4
    finally:
        connexion.close()


def test_backup_corrompu_refuse_sans_toucher_a_rien(tmp_path):
    install = _installer(
        tmp_path / "install",
        backups=("database-sauvegarde-20260101-000001.sqlite",),  # fichier texte factice
    )
    bdd_avant = (install / "data" / "database.sqlite").read_bytes()
    resultat = _lancer(install, "restaurer_sauvegarde", "--dernier")
    assert resultat.returncode == 2
    # Base strictement inchangée (octet par octet) et aucun filet de
    # sécurité créé : le refus a eu lieu AVANT toute écriture.
    assert (install / "data" / "database.sqlite").read_bytes() == bdd_avant
    assert not list((install / "data" / "backups").glob("database-avant-restauration-*.sqlite"))


def test_fichier_n_une_base_refuse(tmp_path):
    install = _installer(
        tmp_path / "install",
        backups=("pas-une-base.sqlite",),
    )
    bdd_avant = (install / "data" / "database.sqlite").read_bytes()
    resultat = _lancer(install, "restaurer_sauvegarde", "--fichier", "data/backups/pas-une-base.sqlite")
    assert resultat.returncode == 2
    assert (install / "data" / "database.sqlite").read_bytes() == bdd_avant


def test_backups_vides_dernier_erreur_claire(tmp_path):
    install = _installer(tmp_path / "install")  # data/backups/ vide
    bdd_avant = (install / "data" / "database.sqlite").read_bytes()
    resultat = _lancer(install, "restaurer_sauvegarde", "--dernier")
    assert resultat.returncode == 1
    assert (install / "data" / "database.sqlite").read_bytes() == bdd_avant
