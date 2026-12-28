# Manga Organizer

[English](README.md) · **Français**

Application web pour gérer une collection de mangas numériques : inventaire des bibliothèques, métadonnées, import des nouveaux fichiers et suivi des volumes manquants.

![Une bibliothèque : couvertures, état de chaque série et volumes possédés](docs/screenshots/bibliotheque.jpg)

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/fiche-serie.jpg" alt="Fiche d'une série"><br><sub>Fiche d'une série : métadonnées MangaBaka, volumes manquants, fichiers</sub></td>
    <td width="50%"><img src="docs/screenshots/bibliotheques.jpg" alt="Liste des bibliothèques"><br><sub>Les bibliothèques et la recherche globale</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/decouvrir.jpg" alt="Page Découvrir"><br><sub>Découvrir : trouver une nouvelle série et l'ajouter</sub></td>
    <td width="50%"><img src="docs/screenshots/surveillance.jpg" alt="Surveillance des volumes manquants"><br><sub>Surveillance des volumes manquants et téléchargements</sub></td>
  </tr>
</table>

## Fonctionnalités

**Bibliothèques**
- Plusieurs bibliothèques, chacune pointant vers un dossier du disque
- Scan des séries et des volumes : numéros, volumes manquants, nombre de pages
- Filtres et recherche dans les séries par titre ou auteur (accents et variantes d'écriture japonaises comme Ito/Itou ignorés), tags, marquage des one-shots
- Sur la fiche d'une série, un clic sur un auteur, un éditeur, un genre, un thème, une team, un tag, une année... liste les séries avec la même valeur dans toutes les bibliothèques
- Tags des séries lus dans les fichiers : teams, type (digital, scan, scan SP, scan DP) et résolution des pages, avec filtres
- Scan approfondi : mesure la largeur des pages de chaque fichier sur ses premières images (nombre d'images réglable), pour une série (bouton sur sa fiche), une bibliothèque ou toutes, avec une fenêtre de résultats : décompte par format de fichier et fichiers qui n'ont pas pu être mesurés, avec la raison
- Fichiers abîmés : une page illisible est sautée et les suivantes sont mesurées ; les fichiers abîmés ou illisibles sont listés, dans la fenêtre de résultats et sur la fiche de la série, avec les pages concernées et un bouton pour chercher un remplaçant sur Prowlarr
- Volumes à améliorer : un seuil de qualité (largeur minimale des pages, team préférée exigée) marque les volumes en dessous sur les fiches des séries, avec un filtre dans la bibliothèque ; la surveillance peut en chercher de meilleures versions sur Prowlarr et ne garde que les résultats que l'import prendrait à la place du fichier
- Doublons : une fenêtre liste les volumes présents en plusieurs fichiers dans une bibliothèque (chapitres, hors-séries et demi-volumes ne sont pas pris pour des copies), propose le fichier à garder selon la règle de l'import, et déplace les autres dans le dossier _old_files du répertoire d'import, sans jamais les supprimer. Un second onglet liste les séries présentes plusieurs fois sous des noms différents (titre français ou japonais, points au lieu d'espaces), dans une ou plusieurs bibliothèques, grâce à leur fiche MangaBaka ; on peut les fusionner dans un seul dossier après avoir vu le plan (le meilleur exemplaire de chaque volume reste, les autres vont dans _old_files) ou indiquer que ce ne sont pas des doublons
- ComicInfo.xml : écrit les métadonnées de la série (titre, numéro, auteurs, éditeur, genres, thèmes, lien MangaBaka, sens de lecture, team) dans les fichiers CBZ, pour une série ou une bibliothèque entière, lues par Komga, Kavita et la plupart des lecteurs. Un ComicInfo.xml existant garde ses autres champs
- Renommage des fichiers d'une série selon un modèle, avec aperçu avant application
- Renommage d'une série (son dossier) depuis sa fiche, avec ses titres MangaBaka au choix
- Suppression d'une série depuis sa fiche : la fiche seule, ou la fiche et ses fichiers
- Déplacement de séries d'une bibliothèque à une autre

**Métadonnées ([MangaBaka](https://mangabaka.org))**
- Couverture, statut, nombre de volumes, éditeur, auteurs, années de publication
- Enrichissement d'une bibliothèque entière en tâche de fond, ou série par série
- Association directe par lien MangaBaka pour les séries que la recherche ne trouve pas
- Mise à jour automatique chaque nuit des séries en cours (statut, nombre de volumes)
- Recherche de nouvelles séries et création de leur dossier (page « Découvrir »), nommé d'après le titre saisi ou l'un de ses titres MangaBaka

**Import**
- Import des fichiers d'un dossier vers la bonne série, manuel ou programmé
- Reconnaissance du titre et du numéro de volume dans le nom du fichier
- Création automatique des séries inconnues (optionnelle)
- Doublons : un nouvel exemplaire ne remplace celui de la bibliothèque que s'il est meilleur, par la team (liste ordonnée des teams préférées) et par la résolution des pages mesurée dans l'archive, jamais par la taille du fichier
- Historique des imports avec annulation

**Volumes manquants et nouveautés**
- Détection des volumes manquants et des nouveaux volumes parus
- Recherche sur les indexeurs [Prowlarr](https://prowlarr.com), résultats triés par pertinence, qualité, seeders, taille ou date, résultats éloignés masqués
- Qualité de chaque résultat lue dans son titre : team (teams préférées marquées d'une ★), type (digital, scan) et résolution ; le tri par qualité et la surveillance automatique suivent l'ordre des teams préférées
- Envoi des téléchargements vers qBittorrent ou aMule/eMule, manuel ou automatique

**Administration**
- Comptes utilisateurs avec rôle administrateur
- Journal d'audit : tableau de bord, alertes, exports CSV, JSON et PDF
- Logs techniques consultables dans l'interface (filtres, recherche, suivi en direct, téléchargement), niveau normal ou détaillé
- Notifications Discord (webhook), au choix des événements : volumes envoyés au téléchargement, nouveaux volumes, import automatique, mises à jour MangaBaka, tâches en échec, adresses IP bloquées
- Lien vers Komga : chaque fiche de série ouvre la série dans Komga pour la lire (adresse et clé d'API de Komga dans les paramètres)
- Progression de lecture Komga : séries lues ou en cours marquées sur les vignettes, filtre de lecture (non commencées, en cours, lues), et sur la fiche les volumes lus ou la page atteinte. La progression est celle de l'utilisateur Komga propriétaire de la clé d'API
- Lien vers Kavita : chaque fiche de série ouvre la série dans Kavita pour la lire (adresse et clé d'authentification de Kavita dans les paramètres). **Non testé** avec un vrai serveur Kavita : vos retours sont les bienvenus
- Lien vers le forum ebdz : chaque fiche de série ouvre son sujet sur le forum ou une recherche du titre sur le forum. Le sujet se colle dans la fiche, ou s'associe depuis le forum grâce à un bouton ajouté par un script Tampermonkey. L'application n'envoie jamais de requête au forum
- Identifiants des services tiers chiffrés sur le disque
- Interface en anglais ou en français, au choix de chaque utilisateur (menu latéral ou page de connexion)

## Formats pris en charge

`.cbz`, `.cbr`, `.cb7`, `.zip`, `.rar` (RAR4 et RAR5), `.7z`, `.pdf`, `.epub`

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

Prérequis : Python 3.10 ou plus récent, `unrar` pour les archives RAR, `p7zip-full` pour les archives 7z, `amule-utils` pour l'intégration aMule (optionnel).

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

Un compte `admin` / `admin123` est créé au premier lancement. Un nouveau mot de passe est demandé dès la première connexion ; l'application reste inaccessible tant qu'il n'est pas changé.

Mot de passe administrateur perdu : arrêtez l'application, supprimez `data/users.json` puis relancez-la. Le compte `admin` / `admin123` est recréé (les autres comptes sont perdus, pas les bibliothèques).

## Configuration

Les variables d'environnement sont décrites dans [`.env.example`](.env.example) :

| Variable | Rôle | Défaut |
|---|---|---|
| `SECRET_KEY` | Clé des sessions ; générée et conservée dans `data/` si vide | (vide) |
| `PORT` | Port d'écoute | `5000` |
| `TRUST_PROXY` | Nombre de reverse proxys devant l'application | `0` |
| `SESSION_COOKIE_SECURE` | `true` si l'application est servie en HTTPS | `false` |
| `AMULE_HOST` | Adresse de la machine qui exécute aMule | `host.docker.internal` |
| `LOG_LEVEL` | Niveau des logs (`INFO` ou `DEBUG`) tant qu'il n'a pas été choisi dans Configuration | `INFO` |
| `DEFAULT_LANGUAGE` | Langue de l'interface tant que l'utilisateur n'en a pas choisi une (`en` ou `fr`) | `en` |

Les services externes se configurent dans l'application, page **Configuration** :

- **Prowlarr** : URL, clé API, indexeurs à utiliser
- **qBittorrent** : URL, port, identifiants
- **aMule / eMule** : hôte, port EC (4712 par défaut), mot de passe EC. Côté aMule, activez le serveur EC et les connexions externes.

L'import programmé et la surveillance des volumes se configurent sur les pages **Import** et **Surveillance**.

Les logs techniques sont écrits dans `data/logs/app.log` (5 Mo par fichier, 5 archives) et sur la sortie standard (`docker logs`). La page **Logs** du menu Administration permet de les consulter et de les télécharger ; le niveau **Détaillé** (onglet Journalisation de la page Configuration) ajoute chaque requête et chaque appel à MangaBaka, Prowlarr et qBittorrent, pour le dépannage. Clés d'API et mots de passe sont masqués.

## Technologies

Flask, SQLite, APScheduler, Waitress, JavaScript sans framework. Les crédits complets, avec les licences, sont dans l'application : page Configuration, onglet À propos.

## Licence

Manga Organizer est un logiciel libre distribué sous licence [GNU AGPL-3.0](LICENSE). Vous pouvez l'utiliser, le modifier et le redistribuer. Si vous diffusez une version modifiée, ou si vous la mettez à disposition d'autres personnes par le réseau (en tant que service web), vous devez en publier le code source sous la même licence.

## Données MangaBaka

Les métadonnées viennent de l'API publique MangaBaka (sans clé API), sous licence [CC BY-NC-SA 4.0](https://mangabaka.org/about/data-license) : usage personnel et non commercial, avec attribution.
