"""Migration : ajoute la colonne `ip_address` sur `audit_logs` -- demandé
le 04/12/2026 (point 2 de la feuille de route, lacune du CDC §8 :
l'adresse IP de l'opérateur n'était pas tracée dans le journal d'audit).

Cette migration est sûre à exécuter plusieurs fois : si la colonne existe
déjà, elle ne fait rien. Elle est appelée automatiquement au démarrage de
l'application (voir `app/main.py`), donc rien à faire manuellement. Elle ne
fait QUE créer la colonne (structure) : les lignes déjà en base restent
sans IP (historique antérieur au suivi, c'est voulu -- on ne devine pas
l'IP du passé).
"""
import sqlite3
from pathlib import Path


def migrate(db_path: str = None) -> None:
    if db_path is None:
        db_path = str(Path("data") / "database.sqlite")

    if not Path(db_path).exists():
        # Pas encore de base de données : elle sera créée directement avec
        # le nouveau schéma (colonne déjà présente), rien à migrer.
        return

    conn = sqlite3.connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute("PRAGMA table_info(audit_logs)")
        columns = [row[1] for row in cur.fetchall()]
        if not columns:
            return  # table pas encore créée (base très ancienne/partielle) : rien à migrer ici
        if "ip_address" in columns:
            return  # déjà migré, rien à faire

        print("[migration] Ajout de la colonne 'ip_address' à la table 'audit_logs'...")
        cur.execute("ALTER TABLE audit_logs ADD COLUMN ip_address VARCHAR(64)")
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
