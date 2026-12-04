"""Restaure une sauvegarde (depuis data/backups/) dans data/database.sqlite
-- demandé le 04/12/2026, avec le script compagnon sauvegarder_base.py
(voir aussi la procédure d'équipe dans SAUVEGARDE_RESTORE.md).

Usage : depuis l'installation de l'application (la cible est calculée à
partir de l'emplacement de CE script, pas du dossier courant) :

    python -m app.scripts.restaurer_sauvegarde --lister
    python -m app.scripts.restaurer_sauvegarde --dernier
    python -m app.scripts.restaurer_sauvegarde --fichier data/backups/database-sauvegarde-20261201-020000.sqlite

Sécurités, toutes automatiques et aucune n'est désactivable :

1. Intégrité du backup choisi (PRAGMA integrity_check, en lecture seule)
   AVANT toute écriture : un backup qui ne passe pas son contrôle est
   refusé (exit 2) et rien n'est modifié.
2. Filet de sécurité obligatoire : la base courante est copiée vers
   data/backups/database-avant-restauration-<horodatage>.sqlite et cette
   copie est elle aussi vérifiée, AVANT d'écraser quoi que ce soit. Si la
   restauration s'avère mauvaise, il suffit de refaire la restauration en
   choisissant CE fichier : aucune perte supplémentaire n'est possible.
3. Remplacement atomique : le backup est d'abord copié dans un fichier
   temporaire du même dossier que la base (vérifié à son tour), puis
   renommé sur la vraie base (os.replace, atomique sur le même volume) :
   un échec en cours de copie ne laisse jamais la base mi-écrite.

IMPORTANT : arrêter le serveur (Ctrl+C) AVANT de restaurer si possible.
Un serveur en cours d'exécution continue d'écrire dans le vieux fichier
entre la restauration et son redémarrage : ces écritures seraient perdues.

Codes de sortie : 0 = succès, 1 = erreur générique (usage, aucun backup,
remplacement impossible...), 2 = backup refusé (intégrité non valide).

Bibliothèque standard uniquement : aucun import depuis app.* -- ce script
est pensé pour pouvoir être lancé tel quel depuis une installation de
l'application.
"""
import argparse
import os
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

# Cible : l'installation qui CONTIENT ce script (app/scripts/ -> app/ ->
# racine de l'installation), comme dans sauvegarder_base.py.
INSTALL = Path(__file__).resolve().parent.parent.parent
BDD = INSTALL / "data" / "database.sqlite"
DOSSIER_BACKUPS = INSTALL / "data" / "backups"
PREFIXE_FILET = "database-avant-restauration-"


def verifier_integrite(chemin: Path) -> str:
    """Vérifie l'intégrité d'une base SQLite via PRAGMA
    integrity_check -- ajouté le 04/12/2026, même fonction que dans
    sauvegarder_base.py (les deux scripts doivent rester autonomes, sans
    import entre eux).

    Ouvre le fichier strictement en lecture seule (URI file:...?mode=ro)
    : un fichier corrompu ou tronqué ne doit pas être modifié en quoi
    que ce soit pendant la vérification (pas même la création d'un
    fichier journal). Renvoie "ok" si la vérification est propre, sinon
    le premier message d'erreur (ou le texte de l'exception sqlite3 si le
    fichier ne peut même pas être ouvert ou lu) : cette fonction ne lève
    JAMAIS d'exception, l'appelant s'occupe d'afficher le résultat reçu."""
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


def compter_tables_lignes(chemin: Path) -> str:
    """« N table(s), M sources » -- contrôle de bon sens affiché après la
    restauration (backup vs base restaurée) -- ajouté le 04/12/2026.
    Renvoie « inconnu » si le fichier ne peut pas être lu ; ne lève
    jamais d'exception."""
    try:
        connexion = sqlite3.connect(
            "file:" + str(chemin).replace("\\", "/") + "?mode=ro",
            uri=True,
        )
    except sqlite3.Error:
        return "inconnu"
    try:
        nb_tables = connexion.execute(
            "SELECT COUNT(*) FROM sqlite_master "
            "WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchone()[0]
        try:
            nb_sources = connexion.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
            sources = f"{nb_sources} sources"
        except sqlite3.Error:
            sources = "pas de table sources"
    except sqlite3.Error:
        return "inconnu"
    finally:
        connexion.close()
    return f"{nb_tables} table(s), {sources}"


def lister() -> int:
    """Affiche les backups disponibles, du plus récent au plus ancien."""
    fichiers = (
        [f for f in DOSSIER_BACKUPS.iterdir() if f.is_file()]
        if DOSSIER_BACKUPS.exists()
        else []
    )
    if not fichiers:
        print(f"Aucun backup dans : {DOSSIER_BACKUPS}")
        return 1
    fichiers.sort(key=lambda f: (f.stat().st_mtime, f.name), reverse=True)
    print(f"Backups disponibles dans {DOSSIER_BACKUPS} :")
    for f in fichiers:
        date = datetime.fromtimestamp(f.stat().st_mtime).strftime("%d/%m/%Y %H:%M:%S")
        taille = f.stat().st_size / 1024
        print(f"  {date}   {taille:10.1f} Ko   {f.name}")
    print("Intégrité non vérifiée ici : elle le sera avant toute restauration.")
    return 0


def _resoudre(chemin: Path) -> Path:
    """Chemin relatif résolu relativement à l'installation (pas au dossier
    courant) -- le script peut être lancé de n'importe où."""
    chemin = chemin.expanduser()
    if not chemin.is_absolute():
        chemin = INSTALL / chemin
    return chemin


def restaurer(chemin_arg: Path) -> int:
    """Restaure le backup indiqué dans data/database.sqlite en appliquant
    les trois sécurités du docstring de module. Renvoie le code de sortie."""
    chemin_backup = _resoudre(chemin_arg)
    print("=== Restauration de la base de données ===")
    print(f"Backup à restaurer : {chemin_backup}")

    if not chemin_backup.exists():
        print("Erreur : ce fichier n'existe pas. Rien n'a été fait.", file=sys.stderr)
        return 1

    integrite_backup = verifier_integrite(chemin_backup)
    if integrite_backup != "ok":
        print("REFUS : le backup choisi n'est pas une base de données SQLite valide. "
              "Rien n'a été modifié.", file=sys.stderr)
        print(f"  Résultat du contrôle : {integrite_backup}", file=sys.stderr)
        print("  Relister les backups (--lister) et choisir un autre fichier.", file=sys.stderr)
        return 2
    print("Intégrité du backup : OK")

    # Filet de sécurité obligatoire, avant TOUTE écriture.
    DOSSIER_BACKUPS.mkdir(parents=True, exist_ok=True)
    horodatage = datetime.now().strftime("%Y%m%d-%H%M%S")
    filet = DOSSIER_BACKUPS / f"{PREFIXE_FILET}{horodatage}.sqlite"
    if BDD.exists():
        shutil.copy2(BDD, filet)
        integrite_filet = verifier_integrite(filet)
        if integrite_filet != "ok":
            print("Erreur : le filet de sécurité n'a pas pu être créé validement :", file=sys.stderr)
            print(f"  {integrite_filet}", file=sys.stderr)
            print("Arrêt AVANT d'avoir touché quoi que ce soit : la base d'origine est intacte.",
                  file=sys.stderr)
            return 1
        print(f"Filet de sécurité créé : {filet}")
        print("  (si cette restauration s'avère mauvaise, la refaire en choisissant CE fichier)")
    else:
        print("ATTENTION : pas de base de données courante trouvée -- le filet de "
              "sécurité ne peut pas être créé (rien à sauvegarder : le fichier "
              "d'origine n'existe pas).")

    # Remplacement atomique : copie vérifiée dans le même dossier, puis
    # renommé sur la vraie base (os.replace est atomique sur le même volume).
    temporaire = BDD.parent / f".restaur-{horodatage}.sqlite"
    try:
        shutil.copy2(chemin_backup, temporaire)
        integrite_temporaire = verifier_integrite(temporaire)
        if integrite_temporaire != "ok":
            print("Erreur : la copie du backup n'est plus valide. Arrêt, rien n'a été remplacé.",
                  file=sys.stderr)
            return 1
        os.replace(temporaire, BDD)
    except OSError as erreur:
        print(f"Erreur : la base de données n'a pas pu être remplacée ({erreur}).", file=sys.stderr)
        print("La base d'origine est intacte (le remplacement est atomique).", file=sys.stderr)
        return 1
    finally:
        if temporaire.exists():
            temporaire.unlink()

    integrite_finale = verifier_integrite(BDD)
    print(f"Intégrité de la base restaurée : "
          f"{integrite_finale if integrite_finale != 'ok' else 'OK'}")
    print(f"  Backup    : {compter_tables_lignes(chemin_backup)}")
    print(f"  Restaurée : {compter_tables_lignes(BDD)}")
    if integrite_finale != "ok":
        print("ATTENTION : la base restaurée ne passe PAS son contrôle d'intégrité.", file=sys.stderr)
        print(f"Relancer la restauration en choisissant le filet de sécurité ({filet.name}).",
              file=sys.stderr)

    principal = INSTALL / "app" / "main.py"
    if principal.exists():
        principal.touch()
        print("Rechargement du serveur déclenché (si lancé avec --reload depuis ce dossier).")
    print("Restauration terminée. Prochaines vérifications :")
    print("  - arrêter le serveur proprement (Ctrl+C) puis le relancer,")
    print("  - la page web s'ouvre, une source connue s'affiche,")
    print("  - http://127.0.0.1:8000/version répond.")
    return 0


def main() -> None:
    # Renforcement des flux de sortie : la console Windows fr utilise
    # l'encodage cp1252, où certains caractères ne sont pas encodables
    # -- avec errors="replace", un caractère impricable est remplacé à
    # l'affichage (par "?") au lieu de lever UnicodeEncodeError et de
    # faire échouer tout le script (même traitement que dans
    # sauvegarder_base.py et appliquer_version.py).
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass

    analyseur = argparse.ArgumentParser(
        description="Restaure un backup de data/backups/ dans data/database.sqlite "
                    "(intégrité vérifiée, filet de sécurité obligatoire, "
                    "remplacement atomique).",
    )
    mode = analyseur.add_mutually_exclusive_group()
    mode.add_argument("--lister", action="store_true",
                      help="liste les backups disponibles et arrête")
    mode.add_argument("--dernier", action="store_true",
                      help="restaure le backup le plus récent de data/backups/")
    mode.add_argument("--fichier", metavar="CHEMIN",
                      help="restaure le fichier de backup indiqué (chemin relatif "
                           "résolu depuis le dossier de l'installation)")
    options = analyseur.parse_args()

    if options.lister:
        sys.exit(lister())
    if not (options.dernier or options.fichier):
        analyseur.print_help()
        print("Erreur : préciser --lister, --dernier ou --fichier (jamais de restauration "
              "implicite sans choix explicite).", file=sys.stderr)
        sys.exit(1)

    if options.fichier:
        cible = Path(options.fichier)
    else:
        if not DOSSIER_BACKUPS.exists() or not any(f.is_file() for f in DOSSIER_BACKUPS.iterdir()):
            print("Erreur : aucun backup dans data/backups -- rien à restaurer.", file=sys.stderr)
            sys.exit(1)
        # Le plus récent : tri par date de modification, le nom horodaté
        # départage en cas d'égalité (granularité d'horodatage des
        # lecteurs réseau).
        cible = max((f for f in DOSSIER_BACKUPS.iterdir() if f.is_file()),
                    key=lambda f: (f.stat().st_mtime, f.name))
    sys.exit(restaurer(cible))


if __name__ == "__main__":
    main()
