# Sauvegarde et restauration de la base de données

Ajouté dans la V0.1.47 (04/12/2026). Cette page décrit comment la base
`data/database.sqlite` (toutes les données : sources, radionucléides,
consommations, mouvements, audit) est sauvegardée, et comment la restaurer
en cas de problème.

## Ce qui est sauvegardé, et où

Les sauvegardes sont des copies de la base, dans le dossier
`data/backups/`. Elles sont **jamais versionnées** : ignorées par git,
elles ne partent jamais sur GitHub. Trois types de fichiers dans le
dossier :

| Fichier | Qui le crée |
|---|---|
| `database-avant-maj-<horodatage>.sqlite` | automatiquement, avant chaque mise à jour (`appliquer_version.py`) |
| `database-sauvegarde-<horodatage>.sqlite` | `sauvegarder_base.py` (manuel ou planifié au quotidien) |
| `database-avant-restauration-<horodatage>.sqlite` | automatiquement, avant chaque restauration (filet de sécurité) |

L'horodatage est au format `AAAAmmjj-HHMMSS`.

## Sauvegarde manuelle

Depuis le dossier de l'installation :

```bash
python -m app.scripts.sauvegarder_base
```

(ou directement le python du venv : `.\venv\Scripts\python.exe -m app.scripts.sauvegarder_base`).
Le script crée une sauvegarde horodatée et vérifie l'intégrité du backup
**et** de la base qu'il vient de copier : une base déjà corrompue est
signalée franchement.

L'option `--retenir N` (ex : `--retenir 14`) ne conserve que les N
sauvegardes `database-sauvegarde-*` les plus récentes et supprime les plus
anciennes (jamais les `database-avant-maj-*` ni les
`database-avant-restauration-*`). Sans l'option, rien n'est supprimé.

## Sauvegarde quotidienne (Planificateur de tâches Windows)

Recommandé : une sauvegarde tous les jours à une heure creuse, avec
`--retenir 14` (2 semaines de sauvegardes quotidiennes ; les
sauvegardes avant-maj sont conservées indéfiniment).

**Via l'interface (le plus simple)** :

1. `Win + R`, taper `taskschd.msc`, Entrée.
2. « Créer une tâche (simple) » (clic droit au centre).
3. Nom : `GestionSources-SauvegardeQuotidienne` → Suivant.
4. Déclencheur : **Quotidien**, l'heure de votre choix (ex : 02:00) → Suivant.
5. Action : « Démarrer un programme » :
   - Programme : le chemin du python du venv
     (`...\current\venv\Scripts\python.exe`)
   - Arguments : `-m app.scripts.sauvegarder_base --retenir 14`
   - Démarrer dans : le dossier de l'installation (`...\current`)
6. Terminer.

La tâche s'exécute avec le compte de l'utilisateur connecté — aucun
droit administrateur requis. (Si la machine du serveur ne reste pas
connectée, il faudra passer en « Exécuter que l'utilisateur soit
connecté ou non », qui demande le mot de passe de l'utilisateur.)

**Via la ligne de commande** : l'argument `/TR` de `schtasks` ne permet
pas de choisir le dossier de travail, donc mettre les deux commandes
dans un fichier `.bat` dans le dossier d'installation, par exemple
`sauvegarde_quotidienne.bat` :

```bat
@echo off
cd /d "M:\SCA-SUIVI PHYSIQUE\Inventaires\Gestion des sources\current"
".\venv\Scripts\python.exe" -m app.scripts.sauvegarder_base --retenir 14
```

puis :

```bat
schtasks /Create /TN "GestionSources-SauvegardeQuotidienne" /SC DAILY /ST 02:00 /TR "M:\SCA-SUIVI PHYSIQUE\Inventaires\Gestion des sources\current\sauvegarde_quotidienne.bat"
```

## Vérification d'intégrité (V0.1.49)

`app/scripts/verifier_integrite_base.py` vérifie que la base est saine
(`PRAGMA integrity_check`, lecture seule -- sûr même pendant que le
serveur tourne) et signale un fichier journal abandonné à côté de la
base :

```bat
python app/scripts\verifier_integrite_base.py            # vérification complète (recommandée au moins 1 fois/jour)
python app/scripts\verifier_integrite_base.py --rapide   # quick_check (plus vite, couverture moindre)
python app/scripts\verifier_integrite_base.py --fichier data\backups\<backup>.sqlite   # vérifier un backup avant restauration
```

Codes de sortie : 0 = saine, 1 = corrompue, 2 = fichier manquant --
donc planifiable comme la sauvegarde quotidienne (même mécanisme que
plus haut, par ex. juste après la sauvegarde de 02:00). En cas de
résultat 1 : ne pas laisser tourner, passer à la procédure de
restauration ci-dessous. La base étant sur part réseau (SMB), cette
vérification est particulièrement recommandée -- voir README, section
5quater.

## Procédure de restauration

En cas de pépin (données perdues, mise à jour ratée, base corrompue) :

1. **Arrêter le serveur** (Ctrl+C dans son terminal) si possible. Entre la
   restauration et le redémarrage du serveur, tout ce que le serveur
   écrirait dans la base serait perdu.
2. Lister les sauvegardes disponibles :
   ```bash
   python -m app.scripts.restaurer_sauvegarde --lister
   ```
3. Choisir la bonne : la plus récente **avant** le problème.
   ```bash
   python -m app.scripts.restaurer_sauvegarde --dernier
   ```
   ou un fichier précis :
   ```bash
   python -m app.scripts.restaurer_sauvegarde --fichier data/backups/database-avant-maj-<horodatage>.sqlite
   ```
   Le script se protège tout seul : il vérifie l'intégrité du backup
   choisi (et refuse s'il est invalide), et il crée un filet de sécurité
   `database-avant-restauration-*` avant d'écraser quoi que ce soit —
   aucune perte supplémentaire n'est possible.
4. Relancer le serveur, puis vérifier : la page web s'ouvre, une source
   connue s'affiche, `http://127.0.0.1:8000/version` répond.
5. Si la restauration s'est révélée mauvaise à son tour : relancer la
   restauration en choisissant le fichier `database-avant-restauration-*`
   créé à l'étape 3 — il contient l'état d'avant.

## Limites connues

- Pas de réplication en temps réel : une restauration ramène l'état au
  moment de l'horodatage du backup choisi — les saisies faites entre cet
  horodatage et la restauration sont perdues. Choisir le backup le plus
  récent utile.
- Les backups vivent dans le même dossier que la base : en cas de panne
  du lecteur réseau, il n'y a rien à sauver dans ce dossier — c'est
  l'architecture actuelle, à revoir si l'application grandit (copie hors
  site, ou base déplacée hors SMB).
