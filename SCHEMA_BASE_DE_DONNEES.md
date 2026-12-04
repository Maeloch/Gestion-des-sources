# Schéma de la base de données

Document de référence V0.1.50 (04/12/2026, point 4 de la feuille de
route : livrables formels). Ce document décrit le schéma SQLite de
`data/database.sqlite`, généré directement depuis les modèles
SQLAlchemy (`app/models/*`) : il reflète l'état exact du code de la
V0.1.50. À chaque évolution du schéma (migration dans
`app/scripts/migrate_*.py`), ce document doit être mis à jour avec le
code.

## Conventions

- **Dates** : stockées en ISO `AAAA-MM-JJ` (colonnes `DATE`/`DATETIME`)
  et affichées en `JJ/MM/AAAA` dans l'interface (filtre `date_fr`).
- **Une source physique n'est jamais supprimée** : le champ
  `sources.etat_utilisation` porte le cycle de vie (`en utilisation`,
  `remisée`, `en déchet`, `transférée`, `détruite`) ; la « suppression »
  d'une source est un changement d'état, audité comme tout le reste.
- **Journal d'audit** : toute création, modification, consommation,
  mouvement ou suppression autorisée est tracée dans `audit_logs`
  (qui, quoi, avant/après, depuis quelle IP depuis la V0.1.48). Ces
  lignes ne sont jamais supprimées.
- **Cloisonnement Matière Nucléaire (MN)** : le drapeau
  `sources.matiere_nucleaire` (et le classement automatique par
  isotope — H-3, Li-6, Th, U, Pu) conditionne la visibilité : les rôles
  `admin` et `utilisateur_mn` voient tout, les rôles `utilisateur` et
  `lecteur` ne voient jamais les sources MN (un accès direct par
  identifiant renvoie 404 comme si elle n'existait pas).
- **Opérateur** : les colonnes `utilisateur` (texte, conservé pour la
  lisibilité de l'audit) et `utilisateur_id` (clé étrangère vers
  `users`, rattachée automatiquement lors des actions en direct)
  identifient l'auteur d'une action.

## Diagramme relationnel

```mermaid
erDiagram
    sources {
        VARCHAR(50) id PK
        VARCHAR(11) type
        VARCHAR(14) etat_utilisation
        BOOLEAN matiere_nucleaire
        FLOAT quantite
        INTEGER emplacement_habituel_id FK
        INTEGER emplacement_actuel_id FK
    }
    radionuclides {
        INTEGER id PK
        VARCHAR(50) source_id FK
        VARCHAR(50) nom
        FLOAT activite
        VARCHAR(10) unite_activite
        DATE date_reference
    }
    locations {
        INTEGER id PK
        VARCHAR(100) nom
        VARCHAR(100) site
        VARCHAR(50) batiment
        VARCHAR(50) piece
    }
    movements {
        INTEGER id PK
        VARCHAR(50) source_id FK
        INTEGER from_location_id FK
        INTEGER to_location_id FK
        DATE date_retour_prevue
        DATE date_retour_reelle
    }
    consumptions {
        INTEGER id PK
        VARCHAR(50) source_id FK
        FLOAT quantite_utilisee
        FLOAT masse_avant
        FLOAT masse_apres
    }
    users {
        INTEGER id PK
        VARCHAR(50) username
        VARCHAR(14) role
        BOOLEAN is_active
    }
    audit_logs {
        INTEGER id PK
        VARCHAR(50) utilisateur
        INTEGER utilisateur_id FK
        VARCHAR(11) action
        VARCHAR(50) table_modifiee
        VARCHAR(50) id_source
        VARCHAR(64) ip_address
        DATETIME timestamp
    }
    role_requests {
        INTEGER id PK
        VARCHAR(50) username
        VARCHAR(14) role_demande
        VARCHAR(10) statut
    }
    lara_cache {
        VARCHAR(20) nuclide PK
        FLOAT half_life_years
        FLOAT specific_activity_bq_g
    }

    sources }o--|| locations : "emplacement_habituel_id"
    sources }o--o| locations : "emplacement_actuel_id"
    sources ||--o{ radionuclides : "contient"
    sources ||--o{ movements : "concerne"
    sources ||--o{ consumptions : "concerne"
    locations }o--|| movements : "from_location_id"
    locations }o--|| movements : "to_location_id"
    users }o--o{ audit_logs : "utilisateur_id"
    users }o--o{ consumptions : "utilisateur_id"
    users }o--o{ movements : "utilisateur_id"
```

> `id_source` dans `audit_logs` est une référence *logique* vers
> `sources.id` (pas de contrainte d'intégrité référentielle : l'audit
> doit survivre à toute évolution du schéma des sources). `role_requests`
> et `lara_cache` n'ont pas de clé étrangère déclarée (`username` est une
> référence logique vers `users.username`).

## Description des tables

### `sources`

Inventaire des sources physiques. La clé est l'identifiant de la source
(`id`, ex. `SRC-0001` — numéro de scellement / de fabrication), pas un
entier : c'est ce que l'équipe manipule au quotidien. `quantite` est la
quantité courante (masse ou volume selon `unite_quantite`),
`quantite_initiale` la quantité d'origine ; les consommations décrètent
`quantite`. Les colonnes `volume_recipient*` concernent les sources
gaz/liquide (volume du récepteur).

| Colonne | Type | Nullable | Contrainte |
|---|---|---|---|
| id | `VARCHAR(50)` | non | clé primaire |
| type | `VARCHAR(11)` | non | — |
| etat_physique | `VARCHAR(7)` | non | — |
| etat_utilisation | `VARCHAR(14)` | non | — |
| date_arrivee | `DATE` | non | — |
| num_certificat_etalonnage | `VARCHAR(100)` | oui | — |
| num_source_fabricant | `VARCHAR(100)` | oui | — |
| lien_dossier_admin | `VARCHAR(255)` | oui | — |
| reference_catalogue | `VARCHAR(100)` | oui | — |
| lieu_stockage | `VARCHAR(100)` | non | — |
| matiere_nucleaire | `BOOLEAN` | oui | défaut False |
| quantite | `FLOAT` | oui | — |
| unite_quantite | `VARCHAR(11)` | oui | — |
| fournisseur | `VARCHAR(150)` | oui | — |
| commentaire | `VARCHAR(1000)` | oui | — |
| quantite_initiale | `FLOAT` | oui | — |
| volume_recipient_litres | `FLOAT` | oui | — |
| volume_recipient | `FLOAT` | oui | — |
| unite_volume | `VARCHAR(11)` | oui | — |
| emplacement_actuel_id | `INTEGER` | oui | FK -> locations.id |
| emplacement_habituel_id | `INTEGER` | oui | FK -> locations.id |

### `radionuclides`

Radionucléides contenus dans une source (une source en contient un ou
plusieurs). `activite` est l'activité à la `date_reference` — la
décroissance radioactive est calculée à la volée à partir de là (service
`app/services/`). `periode` est la période de demi-vie en jours (remplie
depuis LaraWeb via `lara_cache`). `activite_est_specifique` marque les
activités spécifiques (Bq/g) plutôt que totales.

| Colonne | Type | Nullable | Contrainte |
|---|---|---|---|
| id | `INTEGER` | non | clé primaire |
| source_id | `VARCHAR(50)` | non | FK -> sources.id |
| nom | `VARCHAR(50)` | non | — |
| activite | `FLOAT` | non | — |
| unite_activite | `VARCHAR(10)` | non | — |
| date_reference | `DATE` | non | — |
| periode | `FLOAT` | oui | — |
| lien_laraweb | `VARCHAR(255)` | oui | — |
| activite_est_specifique | `BOOLEAN` | non | défaut False |

### `locations`

Lieux de stockage (site / bâtiment / pièce). Servent aussi de
destination d'emprunt et comme emplacement habituel/actuel des sources.

| Colonne | Type | Nullable | Contrainte |
|---|---|---|---|
| id | `INTEGER` | non | clé primaire |
| nom | `VARCHAR(100)` | non | — |
| description | `VARCHAR(255)` | oui | — |
| site | `VARCHAR(100)` | oui | — |
| batiment | `VARCHAR(50)` | oui | — |
| piece | `VARCHAR(50)` | oui | — |

### `movements`

Mouvements / emprunts d'une source d'un lieu à un autre, avec date de
retour prévue et réelle. Un emprunt est un aller-retour simple (pas de
chaîne A → B → C — limite connue documentée dans le README, section 6).

| Colonne | Type | Nullable | Contrainte |
|---|---|---|---|
| id | `INTEGER` | non | clé primaire |
| source_id | `VARCHAR(50)` | non | FK -> sources.id |
| from_location_id | `INTEGER` | oui | FK -> locations.id |
| to_location_id | `INTEGER` | oui | FK -> locations.id |
| timestamp | `DATETIME` | non | défaut expr. |
| commentaire | `VARCHAR(255)` | oui | — |
| date_retour_prevue | `DATE` | oui | — |
| date_retour_reelle | `DATE` | oui | — |
| utilisateur | `VARCHAR(50)` | oui | — |
| utilisateur_id | `INTEGER` | oui | FK -> users.id |

### `consumptions`

Utilisation (consommation ou pesée) d'une source : quantité utilisée,
ou masses avant/après pour les pesées. Chaque ligne décrémente la
`quantite` courante de la source et est tracée dans l'audit.

| Colonne | Type | Nullable | Contrainte |
|---|---|---|---|
| id | `INTEGER` | non | clé primaire |
| source_id | `VARCHAR(50)` | non | FK -> sources.id |
| quantite_utilisee | `FLOAT` | non | — |
| timestamp | `DATETIME` | non | défaut expr. |
| commentaire | `VARCHAR(255)` | oui | — |
| utilisateur | `VARCHAR(50)` | oui | — |
| masse_avant | `FLOAT` | oui | — |
| masse_apres | `FLOAT` | oui | — |
| utilisateur_id | `INTEGER` | oui | FK -> users.id |

### `audit_logs`

Journal d'audit : qui (`utilisateur`, `utilisateur_id`), quand
(`timestamp`), où (`ip_address` depuis la V0.1.48), sur quoi
(`table_modifiee`, `id_source`, `champ_modifie`), avec les valeurs
avant/après. Actions : CREATE, UPDATE, DELETE, UTILISATION, PESEE,
EMPRUNT, RETOUR, IMPORT. Les lignes ne sont jamais supprimées ; le
filtrage par plage de dates est fait côté serveur (V0.1.48).

| Colonne | Type | Nullable | Contrainte |
|---|---|---|---|
| id | `INTEGER` | non | clé primaire |
| utilisateur | `VARCHAR(50)` | non | — |
| utilisateur_id | `INTEGER` | oui | FK -> users.id |
| action | `VARCHAR(11)` | non | — |
| table_modifiee | `VARCHAR(50)` | non | — |
| id_source | `VARCHAR(50)` | oui | — |
| champ_modifie | `VARCHAR(50)` | oui | — |
| valeur_avant | `VARCHAR(255)` | oui | — |
| valeur_apres | `VARCHAR(255)` | oui | — |
| timestamp | `DATETIME` | non | défaut expr. |
| ip_address | `VARCHAR(64)` | oui | — |

### `users`

Comptes et rôles. `role` ∈ {`admin`, `utilisateur_mn`, `utilisateur`,
`lecteur`} (visibilité MN : voir Conventions). `is_active` = accès
révoqué/réactivé (pas de suppression de compte — même philosophie que
les sources).

| Colonne | Type | Nullable | Contrainte |
|---|---|---|---|
| id | `INTEGER` | non | clé primaire |
| username | `VARCHAR(50)` | non | — |
| email | `VARCHAR(100)` | oui | — |
| hashed_password | `VARCHAR(255)` | oui | — |
| full_name | `VARCHAR(100)` | oui | — |
| is_active | `BOOLEAN` | non | défaut True |
| role | `VARCHAR(14)` | non | défaut lecteur |

### `role_requests`

Demandes de changement de rôle en auto-service : un utilisateur demande
un rôle, un administrateur approuve ou rejette (`statut`),
`traite_par`/`date_traitement` traçant la décision.

| Colonne | Type | Nullable | Contrainte |
|---|---|---|---|
| id | `INTEGER` | non | clé primaire |
| username | `VARCHAR(50)` | non | — |
| role_demande | `VARCHAR(14)` | non | — |
| statut | `VARCHAR(10)` | non | défaut en_attente |
| commentaire | `VARCHAR(500)` | oui | — |
| date_demande | `DATETIME` | non | défaut expr. |
| traite_par | `VARCHAR(50)` | oui | — |
| date_traitement | `DATETIME` | oui | — |

### `lara_cache`

Cache des propriétés des radionucléides obtenues depuis LaraWeb (LNHB) :
demi-vie (années et secondes), activité spécifique, référence. Permet de
ne pas re-interroger le site à chaque calcul. Pur cache : se reconstruit
en le vidant.

| Colonne | Type | Nullable | Contrainte |
|---|---|---|---|
| nuclide | `VARCHAR(20)` | non | clé primaire |
| element | `VARCHAR(50)` | oui | — |
| z | `INTEGER` | oui | — |
| half_life_years | `FLOAT` | oui | — |
| half_life_seconds | `FLOAT` | oui | — |
| specific_activity_bq_g | `FLOAT` | oui | — |
| reference | `VARCHAR(255)` | oui | — |
| fetched_at | `DATETIME` | non | défaut expr. |
