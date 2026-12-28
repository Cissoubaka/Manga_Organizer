# Manga Organizer

**English** · [Français](README_fr.md)

Web application to manage a digital manga collection: library inventory, metadata, importing new files and tracking missing volumes.

![A library: covers, status of each series and owned volumes](docs/screenshots/en/library.jpg)

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/en/series-sheet.jpg" alt="Series sheet"><br><sub>Series sheet: MangaBaka metadata, missing volumes, files</sub></td>
    <td width="50%"><img src="docs/screenshots/en/libraries.jpg" alt="Library list"><br><sub>Libraries and global search</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/en/discover.jpg" alt="Discover page"><br><sub>Discover: find a new series and add it</sub></td>
    <td width="50%"><img src="docs/screenshots/en/monitoring.jpg" alt="Missing volume monitoring"><br><sub>Missing volume monitoring and downloads</sub></td>
  </tr>
</table>

## Features

**Libraries**
- Several libraries, each pointing to a folder on disk
- Scan of series and volumes: numbers, missing volumes, page count
- Filters and search in series by title or author (accents and Japanese spelling variants such as Ito/Itou ignored), tags, one-shot marking
- On a series sheet, a click on an author, publisher, genre, theme, team, tag, year... lists the series with the same value in all the libraries
- Series tags read from the files: release teams, type (digital, scan, scan SP, scan DP) and page resolution, with filters
- Deep scan: measures the page width of every file on its first images (number of images set in the settings), for one series (button on its sheet), a whole library or all of them, with a results window: counts by file format and the files that could not be measured, with the reason
- Damaged files: a page that cannot be read is skipped and the next ones are measured; damaged and unreadable files are listed, in the results window and on the series sheet, with the pages concerned and a button to search a replacement on Prowlarr
- Volumes to improve: a quality threshold (minimum page width, preferred team required) marks the volumes below it on the series sheets, with a filter in the library; monitoring can look for better copies of them on Prowlarr and keeps only the results the import would take in place of the file
- Duplicates: a window lists the volumes present in several files in a library (chapters, spin-offs and half volumes are not mistaken for copies), suggests the copy to keep by the import rule, and moves the others to the _old_files folder of the import folder, never deleting them. A second tab lists the series present several times under different names (French or Japanese title, dots instead of spaces), in one library or several, thanks to their MangaBaka match; they can be merged into one folder after reviewing the plan (the best copy of each volume stays, the others go to _old_files) or marked as not duplicates
- ComicInfo.xml: writes the series metadata (title, number, authors, publisher, genres, themes, MangaBaka link, reading direction, team) into the CBZ files, for one series or a whole library, read by Komga, Kavita and most readers. An existing ComicInfo.xml keeps its other fields
- Renaming of a series' files from a pattern, with a preview before applying
- Renaming of a series (its folder) from its sheet, with its MangaBaka titles to choose from
- Deletion of a series from its sheet: the sheet only, or the sheet and its files
- Moving series from one library to another

**Metadata ([MangaBaka](https://mangabaka.org))**
- Cover, status, number of volumes, publisher, authors, publication years
- Enrichment of a whole library as a background task, or series by series
- Direct linking with a MangaBaka link for series the search does not find
- Nightly automatic update of ongoing series (status, number of volumes)
- Search for new series and creation of their folder ("Discover" page), named after the title you typed or any of its MangaBaka titles

**Import**
- Import of the files of a folder into the right series, manual or scheduled
- Recognition of the title and volume number in the file name
- Automatic creation of unknown series (optional)
- Duplicates: a new copy replaces the one in the library only if it is better, by team (ordered list of preferred teams) and by page resolution measured in the archive, never by file size
- Import history with undo

**Missing volumes and new releases**
- Detection of missing volumes and newly released volumes
- Search on [Prowlarr](https://prowlarr.com) indexers, results sorted by relevance, quality, seeders, size or date, distant results hidden
- Quality of each result read from its title: team (preferred teams marked with ★), type (digital, scan) and resolution; the quality sort and automatic monitoring follow the order of the preferred teams
- Sending downloads to qBittorrent or aMule/eMule, manually or automatically

**Administration**
- User accounts with an administrator role
- Audit log: dashboard, alerts, CSV, JSON and PDF exports
- Technical logs viewable in the interface (filters, search, live follow, download), normal or detailed level
- Discord notifications (webhook), with the choice of events: volumes sent for download, new volumes, automatic import, MangaBaka updates, failed tasks, blocked IP addresses
- Komga link: each series sheet opens the series in Komga to read it (Komga address and API key in the settings)
- Komga reading progress: read or in-progress series marked on the cards, a reading filter (not started, reading, read), and on the sheet the volumes read or the page reached. The progress is the one of the Komga user owning the API key
- Kavita link: each series sheet opens the series in Kavita to read it (Kavita address and auth key in the settings). **Untested** against a real Kavita server: feedback welcome
- ebdz forum link: each series sheet opens its topic on the forum or a forum search on its title. The topic is pasted in the sheet, or linked from the forum with a button added by a Tampermonkey script. The application never sends any request to the forum
- Third-party service credentials encrypted on disk
- Interface in English or French, chosen by each user (side menu or login page)

## Supported formats

`.cbz`, `.cbr`, `.cb7`, `.zip`, `.rar` (RAR4 and RAR5), `.7z`, `.pdf`, `.epub`

## Installation with Docker

Published image: `cissoubaka/manga-organizer` (amd64 and arm64).

```bash
git clone https://github.com/Cissoubaka/Manga_Organizer.git
cd Manga_Organizer
cp docker-compose.example.yml docker-compose.yml
cp .env.example .env
```

In `docker-compose.yml`, add the line `image: cissoubaka/manga-organizer:latest` (or `build: .` to build the image locally) and replace `/path/to/library/` with the folder containing your manga. Then:

```bash
docker compose up -d
docker compose logs -f manga-organizer   # logs
```

The application is available at http://localhost:5000.

All data (database, covers, settings, users) lives in the `./data` volume: it is the only folder to back up.

## Installation without Docker

Requirements: Python 3.10 or newer, `unrar` for RAR archives, `p7zip-full` for 7z archives, `amule-utils` for the aMule integration (optional).

```bash
git clone https://github.com/Cissoubaka/Manga_Organizer.git
cd Manga_Organizer
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python run.py
```

## First start

An `admin` / `admin123` account is created on first launch. A new password is required at the first login; the application stays inaccessible until it is changed.

Lost administrator password: stop the application, delete `data/users.json`, then start it again. The `admin` / `admin123` account is recreated (other accounts are lost, libraries are not).

## Configuration

Environment variables are described in [`.env.example`](.env.example):

| Variable | Purpose | Default |
|---|---|---|
| `SECRET_KEY` | Session key; generated and kept in `data/` if empty | (empty) |
| `PORT` | Listening port | `5000` |
| `TRUST_PROXY` | Number of reverse proxies in front of the application | `0` |
| `SESSION_COOKIE_SECURE` | `true` if the application is served over HTTPS | `false` |
| `AMULE_HOST` | Address of the machine running aMule | `host.docker.internal` |
| `LOG_LEVEL` | Log level (`INFO` or `DEBUG`) until one is chosen in Settings | `INFO` |
| `DEFAULT_LANGUAGE` | Interface language until the user picks one (`en` or `fr`) | `en` |

External services are configured in the application, on the **Settings** page:

- **Prowlarr**: URL, API key, indexers to use
- **qBittorrent**: URL, port, credentials
- **aMule / eMule**: host, EC port (4712 by default), EC password. On the aMule side, enable the EC server and external connections.

Scheduled import and volume monitoring are configured on the **Import** and **Monitoring** pages.

Technical logs are written to `data/logs/app.log` (5 MB per file, 5 archives) and to standard output (`docker logs`). The **Logs** page of the Administration menu lets you view and download them; the **Detailed** level (Logging tab of the Settings page) adds every request and every call to MangaBaka, Prowlarr and qBittorrent, for troubleshooting. API keys and passwords are masked.

## Technologies

Flask, SQLite, APScheduler, Waitress, framework-free JavaScript. The full credits, with licenses, are in the application: Settings page, About tab.

## License

Manga Organizer is free software distributed under the [GNU AGPL-3.0](LICENSE) license. You may use, modify and redistribute it. If you distribute a modified version, or make it available to other people over a network (as a web service), you must publish its source code under the same license.

## MangaBaka data

Metadata comes from the public MangaBaka API (no API key), licensed under [CC BY-NC-SA 4.0](https://mangabaka.org/about/data-license): personal and non-commercial use, with attribution.
