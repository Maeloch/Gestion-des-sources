# Stratégie de sauvegarde et de déploiement

Document de référence V0.1.50 (04/12/2026, point 4 de la feuille de
route : livrables formels). Synthèse formelle des mécanismes de
protection des données et de mise à jour de l'application. Les
procédures détaillées et pas à pas sont dans `SAUVEGARDE_RESTORE.md`
(sauvegarde/restauration), le README section 5bis (mises à jour) et
section 5quater (base sur part réseau).

## 1. Ce qui doit être protégé

| Actif | Où | Protection |
|---|---|---|
| Base de données (`data/database.sqlite`) — toutes les données : sources, radionucléides, consommations, mouvements, audit | sur part réseau (SMB) en production | sauvegardes vérifiées + intégrité + restauration |
| Code de l'application | dépôt GitHub (`Maeloch/Gestion-des-sources`) | git (historique complet) |
| Configuration (`.env`, secrets) | locaux, **jamais versionnés** | — (à reconstituer à la main en cas de perte) |

Les sauvegardes (`data/backups/`) sont **jamais versionnées** : ignorées
par git, elles ne partent jamais sur GitHub.

## 2. Sauvegarde

Trois types de fichiers de sauvegarde, complémentaires :

| Fichier | Quand | Rôle |
|---|---|---|
| `database-avant-maj-<ts>.sqlite` | automatiquement, avant **chaque** mise à jour | filet contre la mise à jour ratée |
| `database-sauvegarde-<ts>.sqlite` | manuellement ou planifiée au quotidien (recommandé) | protection du quotidien, rétention `--retenir N` |
| `database-avant-restauration-<ts>.sqlite` | automatiquement, avant **chaque** restauration | filet contre la mauvaise restauration |

Chaque sauvegarde est **vérifiée** (`PRAGMA integrity_check` sur la
copie ET sur la source, fichiers ouverts en lecture seule). La
restauration ne s'exécute que si le backup est sain, et crée toujours
le filet `avant-restauration` avant d'écraser quoi que ce soit.

**Surveillance** (V0.1.49) : `verifier_integrite_base.py` vérifie
l'intégrité de la base à la demande ou en tâche planifiée (codes de
sortie 0/1/2), et signale un fichier journal abandonné — sur une base
qui vit sur SMB (part réseau), cette vérification quotidienne est
particulièrement recommandée (risque documenté dans le README, section
5quater).

**Cycle recommandé** (à mettre en place une fois, via le
Planificateur de tâches Windows — procédure dans `SAUVEGARDE_RESTORE.md`) :

1. 02:00 — `sauvegarder_base.py --retenir 14` (2 semaines de sauvegardes) ;
2. juste après — `verifier_integrite_base.py` (le code de sortie signale
   toute anomalie).

**Limites connues** : pas de réplication en temps réel (une restauration
ramène l'état au moment du backup choisi) ; les backups vivent sur le
même volume que la base (une panne du lecteur réseau les touche aussi —
à revoir si l'application grandit : copie hors site, ou base déplacée
hors SMB, option la plus sûre à terme).

## 3. Déploiement

- **Version de référence** : la branche `main` du dépôt GitHub — c'est
  la seule version jugée bonne. Le travail se fait sur des branches
  (`feat/…`, `fix/…`) poussées sur GitHub et **jamais mergées sans
  validation humaine**.
- **Version courante en production** : le dossier
  `M:\SCA-SUIVI PHYSIQUE\Inventaires\Gestion des sources\current`, qui
  est lui-même un dépôt git pointant sur le même dépôt GitHub.
- **Application d'une version** : `python app\scripts\appliquer_version.py "<dossier de la production>"`,
  qui fait, dans l'ordre :
  1. sauvegarde de la base (`database-avant-maj-*`) ;
  2. copie des fichiers du repo local vers la production (exclusions
     définies : IA, inventaire local, docs de dev, artefacts Windows) ;
  3. synchronisation git de la production (fetch + `reset --mixed` vers
     l'amont, commit « Mise à jour vers Vx », push) ;
  4. signal de redémarrage (touch de `main.py`) ;
  5. contrôle de la version servie (`http://127.0.0.1:8000/version`
     doit renvoyer la version attendue).
- **Numérotation** : `V0.1.x` — incrémentée à chaque livraison
  (point de la feuille de route, correction de bug, évolution) ;
  affichée en bas de la barre latérale de l'application.
- **Migrations** : tout changement de schéma de base est porté par un
  script idempotent dans `app/scripts/migrate_*.py`, exécuté
  automatiquement au démarrage de l'application — une mise à jour
  « monte » la base existante sans la réinitialiser.

## 4. Scénarios de reprise

| Scénario | Filet utilisé | Procédure |
|---|---|---|
| Base corrompue (intégrité en échec, données illisibles) | `database-sauvegarde-*` le plus récent **sain** | `SAUVEGARDE_RESTORE.md` (arrêter le serveur, `restaurer_sauvegarde.py --dernier` ou `--fichier`) |
| Mise à jour ratée (l'application ne démarre plus ou se comporte mal) | `database-avant-maj-*` + git (rollback du code) | restaurer la base d'avant MAJ, repousser la version précédente |
| Mauvaise restauration | `database-avant-restauration-*` | restaurer ce filet (il contient l'état d'avant la restauration ratée) |
| Données perdues / supprimées par erreur | dernier backup + journal d'audit | restaurer le backup utile ; l'audit indique qui, quand, et quoi |
| Code perdu / abîmé | GitHub | le dépôt est la source de vérité, historique complet |

Principe transversal : **aucune donnée n'est jamais détruite sans
trace** — chaque opération risquée (mise à jour, restauration) crée sa
photo d'avant, et chaque action métier est dans l'audit.

## 5. Livraisons récentes (contexte de cette stratégie)

| Version | Date | Contenu |
|---|---|---|
| V0.1.47 | 04/12/2026 | scripts sauvegarde/restauration + procédure d'équipe + 9 tests |
| V0.1.48 | 04/12/2026 | adresse IP dans l'audit + filtrage par dates côté serveur (CDC §8) |
| V0.1.49 | 04/12/2026 | script de vérification d'intégrité + constat SQLite/SMB documenté |
| V0.1.50 | 04/12/2026 | livrables formels : schéma documenté (`SCHEMA_BASE_DE_DONNEES.md`) + présente stratégie |
