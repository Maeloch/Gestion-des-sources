"""Vérifie l'intégrité de la base de données de l'application -- demandé
le 04/12/2026 (point 3 de la feuille de route : SQLite sur part réseau
SMB, risque de corruption à surveiller).

Usage : depuis n'importe quel dossier de travail (la cible par défaut est
calculée à partir de l'emplacement de CE script, pas du dossier courant) :

    python app/scripts/verifier_integrite_base.py
    python app/scripts/verifier_integrite_base.py --rapide
    python app/scripts/verifier_integrite_base.py --fichier data\\backups\\database-sauvegarde-20261204-060000.sqlite

Ce que fait ce script, dans l'ordre :

1. Vérifie l'intégrité de la base (par défaut data/database.sqlite de
   l'installation qui CONTIENT ce script ; --fichier permet de vérifier
   n'importe quel autre fichier, typiquement un backup avant de le
   restaurer -- le chemin relatif est alors résolu depuis le dossier
   courant). Le fichier est ouvert strictement en lecture seule :
   aucune modification possible, et la vérification est sûre même
   pendant que l'application tourne (c'est une lecture, pas un verrou
   d'exclusivité).
2. Affiche des repères de saine constitution : taille du fichier et
   nombre de tables.
3. Signale (ATTENTION, sans échec) la présence de fichiers journal /
   WAL à côté de la base (-journal, -wal, -shm) : normal tant que
   l'application est en cours d'exécution, mais un journal abandonné
   alors que RIEN ne tourne est un indice classique de session
   interrompue en plein écriture -- d'autant plus à surveiller sur une
   part réseau (voir la section 5quater du README).

Codes de sortie : 0 = base saine (les ATTENTION journal n'y changent
rien), 1 = base corrompue, 2 = fichier manquant ou erreur d'usage.
La vérification est faite avec PRAGMA integrity_check (complet) par
défaut, ou PRAGMA quick_check avec --rapide (beaucoup plus vite sur une
grande base ou une part réseau lente, au prix d'une couverture moindre
-- à réserver aux vérifications fréquentes, un integrity_check complet
devant rester fait au moins une fois par jour).

Bibliothèque standard uniquement (argparse, sqlite3, sys, pathlib) :
aucun import depuis app.* -- ce script est pensé pour pouvoir être
lancé tel quel depuis une installation de l'application, comme
sauvegarder_base.py.
"""
import argparse
import sqlite3
import sys
from pathlib import Path

# Cible : l'installation qui CONTIENT ce script (app/scripts/ -> app/ ->
# racine de l'installation), calculée en tête de fichier : le script se
# comporte donc de la même façon quel que soit le dossier depuis lequel
# il est lancé.
INSTALL = Path(__file__).resolve().parent.parent.parent
BDD_DEFAUT = INSTALL / "data" / "database.sqlite"


def verifier_integrite(chemin: Path, rapide: bool = False) -> str:
    """Vérifie l'intégrité d'une base SQLite (PRAGMA integrity_check,
    ou quick_check si rapide=True) -- même approche que
    sauvegarder_base.verifier_integrite : fichier ouvert strictement en
    lecture seule, fonction qui ne lève JAMAIS d'exception. Renvoie "ok"
    si la vérification est propre, sinon le premier message d'erreur (ou
    le texte de l'exception sqlite3 si le fichier ne peut même pas être
    ouvert) : c'est l'appelant qui affiche et qui décide du code de
    sortie."""
    pragma = "PRAGMA quick_check" if rapide else "PRAGMA integrity_check"
    try:
        connexion = sqlite3.connect(
            "file:" + str(chemin).replace("\\", "/") + "?mode=ro",
            uri=True,
        )
    except sqlite3.Error as erreur:
        return str(erreur)
    try:
        lignes = connexion.execute(pragma).fetchall()
    except sqlite3.Error as erreur:
        return str(erreur)
    finally:
        connexion.close()
    if lignes == [("ok",)]:
        return "ok"
    # integrity_check renvoie normalement au moins une ligne : la valeur
    # de repli ci-dessous ne couvre que le cas inattendu.
    return lignes[0][0] if lignes else "résultat inattendu de " + pragma


def _tailure_lisible(chemin: Path) -> str:
    """Taille du fichier en Ko/Mo arrondis -- simple repère de saine
    constitution (une base qui perd subitement des octets est un
    premier signal d'alarme, à comparer d'une exécution à l'autre)."""
    taille = chemin.stat().st_size
    if taille >= 1024 * 1024:
        return f"{taille / (1024 * 1024):.1f} Mo"
    return f"{taille / 1024:.0f} Ko"


def _nombre_tables(chemin: Path) -> str:
    """Nombre de tables de la base (excluant les tables internes
    sqlite_) -- second repère de saine constitution."""
    try:
        connexion = sqlite3.connect(
            "file:" + str(chemin).replace("\\", "/") + "?mode=ro", uri=True
        )
    except sqlite3.Error as erreur:
        return f"indisponible ({erreur})"
    try:
        (nombre,) = connexion.execute(
            "SELECT COUNT(*) FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchone()
    except sqlite3.Error as erreur:
        return f"indisponible ({erreur})"
    finally:
        connexion.close()
    return str(nombre)


def main() -> None:
    # Renforcement des flux de sortie : la console Windows fr utilise
    # l'encodage cp1252, où certains caractères ne sont pas encodables
    # -- avec errors="replace", un caractère impricable est remplacé à
    # l'affichage (par "?") au lieu de lever UnicodeEncodeError (même
    # traitement que dans sauvegarder_base.py / appliquer_version.py).
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass

    analyseur = argparse.ArgumentParser(
        description="Vérifie l'intégrité de data/database.sqlite (PRAGMA integrity_check).",
    )
    analyseur.add_argument(
        "--fichier",
        default=None,
        metavar="CHEMIN",
        help="fichier à vérifier à la place de la base de l'installation (ex: un backup) ; chemin relatif résolu depuis le dossier courant",
    )
    analyseur.add_argument(
        "--rapide",
        action="store_true",
        help="PRAGMA quick_check au lieu de integrity_check (plus vite, couverture moindre)",
    )
    options = analyseur.parse_args()

    cible = Path(options.fichier).resolve() if options.fichier else BDD_DEFAUT
    print(f"=== Vérification d'intégrité de la base de données ({cible}) ===")
    if not cible.exists():
        print(f"Erreur : le fichier n'existe pas : {cible}", file=sys.stderr)
        sys.exit(2)

    integrite = verifier_integrite(cible, rapide=options.rapide)
    print(f"Taille du fichier : {_tailure_lisible(cible)}")
    print(f"Nombre de tables : {_nombre_tables(cible)}")
    print(
        f"Intégrité ({'PRAGMA quick_check' if options.rapide else 'PRAGMA integrity_check'}) : "
        + (integrite if integrite != "ok" else "OK")
    )

    # Journal abandonné : indice de session interrompue en plein écriture.
    # Signalé mais NON bloquant : si l'application est en train de
    # tourner, ces fichiers sont parfaitement normaux.
    journaux = [
        nom
        for nom in ("-journal", "-wal", "-shm")
        if (cible.parent / (cible.name + nom)).exists()
    ]
    if journaux:
        print(
            "ATTENTION : fichiers journal à côté de la base : "
            + ", ".join(journaux)
            + " -- normal si l'application est en cours d'exécution ; sinon, "
            "indice de session interrompue en plein écriture (voir README, "
            "section 5quater).",
            file=sys.stderr,
        )

    if integrite != "ok":
        print(
            "Erreur : la base n'est PAS saine : " + integrite,
            file=sys.stderr,
        )
        print(
            "A ne pas ignorer : restaurer la sauvegarde la plus récente "
            "saine (voir SAUVEGARDE_RESTORE.md), puis investiguer.",
            file=sys.stderr,
        )
        sys.exit(1)

    print("\nTerminé. La base est saine.")


if __name__ == "__main__":
    main()
