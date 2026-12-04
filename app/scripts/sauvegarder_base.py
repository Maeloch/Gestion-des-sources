"""Crée une sauvegarde de la base de données de l'application, vérifiée
par PRAGMA integrity_check -- demandé le 04/12/2026.

Usage : depuis n'importe quel dossier de travail (la cible est calculée
à partir de l'emplacement de CE script, pas du dossier courant) :

    python app/scripts/sauvegarder_base.py
    python app/scripts/sauvegarder_base.py --retenir 10

Ce que fait ce script, dans l'ordre :

1. Sauvegarde data/database.sqlite de l'installation qui CONTIENT ce
   script dans data/backups/, sous le nom
   database-sauvegarde-AAAAmmjj-HHMMSS.sqlite (shutil.copy2, qui
   préserve les dates du fichier).
2. Vérifie l'intégrité du backup ET de la base source (PRAGMA
   integrity_check, fichiers ouverts strictement en lecture seule) et
   affiche les deux résultats. Si la base source est déjà corrompue, un
   message ATTENTION est affiché sur stderr (le backup est pourtant
   conservé : c'est une photo du moment -- l'échec n'est signalé que si
   le BACKUP lui-même n'est pas sain).
3. Si --retenir N est fourni : ne conserve que les N backups
   database-sauvegarde-*.sqlite les plus récents de data/backups/ (le
   nom horodaté se trie chronologiquement) et supprime les plus anciens
   un à un, en affichant chaque suppression. Les fichiers
   database-avant-maj-* et database-avant-restauration-* (créés par
   d'autres scripts, ex: appliquer_version.py) ne sont JAMAIS touchés :
   le motif glob ne les matche pas exprès.

Bibliothèque standard uniquement (argparse, shutil, sqlite3, sys,
datetime, pathlib) : aucun import depuis app.* -- ce script est pensé
pour pouvoir être lancé tel quel depuis une installation de
l'application.
"""
import argparse
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

# Cible : l'installation qui CONTIENT ce script (app/scripts/ -> app/ ->
# racine de l'installation), calculée en tête de fichier : le script se
# comporte donc de la même façon quel que soit le dossier depuis lequel
# il est lancé.
INSTALL = Path(__file__).resolve().parent.parent.parent
BDD = INSTALL / "data" / "database.sqlite"
DOSSIER_BACKUPS = INSTALL / "data" / "backups"
PREFIXE_SAUVEGARDE = "database-sauvegarde-"


def verifier_integrite(chemin: Path) -> str:
    """Vérifie l'intégrité d'une base SQLite via PRAGMA
    integrity_check -- ajouté le 04/12/2026.

    Ouvre le fichier strictement en lecture seule (URI file:...?mode=ro)
    : un fichier corrompu ou tronqué ne doit pas être modifié en quoi
    que ce soit pendant la vérification (pas même la création d'un
    fichier journal). Renvoie "ok" si la vérification est propre, sinon
    le premier message d'erreur (ou le texte de l'exception sqlite3 si
    le fichier ne peut même pas être ouvert ou lu) : cette fonction ne
    lève JAMAIS d'exception, l'appelant s'occupe d'afficher le résultat
    reçu."""
    try:
        connexion = sqlite3.connect(
            "file:" + str(chemin).replace("\\", "/") + "?mode=ro",
            uri=True,
        )
    except sqlite3.Error as erreur:
        return str(erreur)
    try:
        lignes = connexion.execute("PRAGMA integrity_check").fetchall()
    except sqlite3.Error as erreur:
        return str(erreur)
    finally:
        connexion.close()
    if lignes == [("ok",)]:
        return "ok"
    # integrity_check renvoie normalement au moins une ligne : la valeur
    # de repli ci-dessous ne couvre que le cas inattendu.
    return lignes[0][0] if lignes else "résultat inattendu de PRAGMA integrity_check"


def main() -> None:
    # Renforcement des flux de sortie : la console Windows fr utilise
    # l'encodage cp1252, où certains caractères ne sont pas encodables
    # -- avec errors="replace", un caractère impricable est remplacé à
    # l'affichage (par "?") au lieu de lever UnicodeEncodeError et de
    # faire échouer tout le script (même traitement que dans
    # appliquer_version.py).
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass

    analyseur = argparse.ArgumentParser(
        description="Sauvegarde (copie vérifiée) de data/database.sqlite dans data/backups/.",
    )
    analyseur.add_argument(
        "--retenir",
        type=int,
        default=None,
        metavar="N",
        help="ne conserver que les N sauvegardes database-sauvegarde-*.sqlite les plus récentes",
    )
    options = analyseur.parse_args()
    if options.retenir is not None and options.retenir < 1:
        print("Erreur : --retenir doit être un entier supérieur ou égal à 1.", file=sys.stderr)
        sys.exit(1)

    print(f"=== Sauvegarde de la base de données ({BDD}) ===")
    if not BDD.exists():
        print(f"Erreur : la base de données n'existe pas : {BDD}", file=sys.stderr)
        sys.exit(1)

    DOSSIER_BACKUPS.mkdir(parents=True, exist_ok=True)
    horodatage = datetime.now().strftime("%Y%m%d-%H%M%S")
    destination = DOSSIER_BACKUPS / f"{PREFIXE_SAUVEGARDE}{horodatage}.sqlite"
    shutil.copy2(BDD, destination)
    print(f"Base sauvegardée : {destination}")

    integrite_backup = verifier_integrite(destination)
    integrite_source = verifier_integrite(BDD)
    print(f"Intégrité du backup : {integrite_backup if integrite_backup != 'ok' else 'OK'}")
    print(f"Intégrité de la base en cours : {integrite_source if integrite_source != 'ok' else 'OK'}")

    if integrite_source != "ok":
        print("ATTENTION : la base de données en cours n'est PAS saine : elle était déjà "
              "corrompue AVANT la sauvegarde -- à investiguer (le backup, lui, est "
              "pourtant conservé).", file=sys.stderr)

    if options.retenir is not None:
        # Le nom horodaté (AAAAmmjj-HHMMSS) se trie chronologiquement :
        # triés par nom, les N derniers sont les plus récents. Le backup
        # à l'instant créé est compté dans la liste, comme il se doit.
        # Le motif ne matche PAS les fichiers database-avant-maj-* ni
        # database-avant-restauration-* : ce sont des sauvegardes créées
        # par d'autres scripts, et ce script ne doit JAMAIS les toucher.
        sauvegardes = sorted(DOSSIER_BACKUPS.glob(f"{PREFIXE_SAUVEGARDE}*.sqlite"))
        a_supprimer = sauvegardes[:-options.retenir]
        for ancienne in a_supprimer:
            ancienne.unlink()
            print(f"Suppression de l'ancienne sauvegarde : {ancienne}")

    if integrite_backup != "ok":
        print(f"Erreur : le backup créé n'est PAS sain : {integrite_backup}", file=sys.stderr)
        sys.exit(1)

    print("\nTerminé.")


if __name__ == "__main__":
    main()
