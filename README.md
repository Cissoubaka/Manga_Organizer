# Manga Organizer

Application web pour gérer une collection de mangas numériques : inventaire des bibliothèques, métadonnées, import des nouveaux fichiers et suivi des volumes manquants.

## Fonctionnalités

**Bibliothèques**
- Plusieurs bibliothèques, chacune pointant vers un dossier du disque
- Scan des séries et des volumes : numéros, volumes manquants, nombre de pages
- Filtres et recherche dans les séries, tags, marquage des one-shots
- Renommage des fichiers d'une série selon un modèle, avec aperçu avant application
- Déplacement de séries d'une bibliothèque à une autre

**Métadonnées ([MangaBaka](https://mangabaka.org))**
- Couverture, statut, nombre de volumes, éditeur, auteurs, années de publication
- Enrichissement d'une bibliothèque entière en tâche de fond, ou série par série
- Recherche de nouvelles séries et création de leur dossier (page « Découvrir »)

**Import**
- Import des fichiers d'un dossier vers la bonne série, manuel ou programmé
- Reconnaissance du titre et du numéro de volume dans le nom du fichier
- Création automatique des séries inconnues (optionnelle)
- Gestion des doublons et des remplacements, historique des imports avec annulation

**Volumes manquants et nouveautés**
- Détection des volumes manquants et des nouveaux volumes parus
- Recherche sur les indexeurs [Prowlarr](https://prowlarr.com)
- Envoi des téléchargements vers qBittorrent ou aMule/eMule, manuel ou automatique

**Administration**
- Comptes utilisateurs avec rôle administrateur
- Journal d'audit : tableau de bord, alertes, exports CSV, JSON et PDF
- Identifiants des services tiers chiffrés sur le disque

## Formats pris en charge

`.cbz`, `.cbr`, `.zip`, `.rar` (RAR4 et RAR5), `.pdf`, `.epub`

## Installation avec Docker

Image publiée : `cissoubaka/manga-organizer` (amd64 et arm64).

```bash
git clone https://github.com/Cissoubaka/Manga_Organizer.git
cd Manga_Organizer
cp docker-compose.example.yml docker-compose.yml
cp .env.example .env
```

Dans `docker-compose.yml`, ajoutez la ligne `image: cissoubaka/manga-organizer:latest` (ou `build: .` pour construire l'image localement) et remplacez `/path/to/library/` par le dossier contenant vos mangas. Puis :

```bash
docker compose up -d
docker compose logs -f manga-organizer   # logs
```

L'application est accessible sur http://localhost:5000.

Toutes les données (base, couvertures, configuration, utilisateurs) sont dans le volume `./data` : c'est le seul dossier à sauvegarder.

## Installation sans Docker

Prérequis : Python 3.10 ou plus récent, `unrar` pour les archives RAR, `amule-utils` pour l'intégration aMule (optionnel).

```bash
git clone https://github.com/Cissoubaka/Manga_Organizer.git
cd Manga_Organizer
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python run.py
```

## Premier démarrage

Un compte `admin` / `admin123` est créé au premier lancement. **Changez ce mot de passe dès la première connexion** (page Utilisateurs).

En cas de mot de passe perdu : `python reset_admin_password.py` (dans le conteneur : `docker exec -it manga-organizer python3 reset_admin_password.py`).

## Configuration

Les variables d'environnement sont décrites dans [`.env.example`](.env.example) :

| Variable | Rôle | Défaut |
|---|---|---|
| `SECRET_KEY` | Clé des sessions ; générée et conservée dans `data/` si vide | (vide) |
| `PORT` | Port d'écoute | `5000` |
| `TRUST_PROXY` | Nombre de reverse proxys devant l'application | `0` |
| `SESSION_COOKIE_SECURE` | `true` si l'application est servie en HTTPS | `false` |
| `AMULE_HOST` | Adresse de la machine qui exécute aMule | `host.docker.internal` |

Les services externes se configurent dans l'application, page **Configuration** :

- **Prowlarr** : URL, clé API, indexeurs à utiliser
- **qBittorrent** : URL, port, identifiants
- **aMule / eMule** : hôte, port EC (4712 par défaut), mot de passe EC. Côté aMule, activez le serveur EC et les connexions externes.

L'import programmé et la surveillance des volumes se configurent sur les pages **Import** et **Surveillance**.

## Technologies

Flask, SQLite, APScheduler, Waitress, JavaScript sans framework.

## Données MangaBaka

Les métadonnées viennent de l'API publique MangaBaka (sans clé API), sous licence [CC BY-NC-SA 4.0](https://mangabaka.org/about/data-license) : usage personnel et non commercial, avec attribution.
