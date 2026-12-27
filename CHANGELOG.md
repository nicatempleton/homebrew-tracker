# Changelog

## 1.9.0 (2026-12-27)

### Added

- **Packed status** for entries that are boxed up with their paperwork and shipping label, ready to send or drop off. Choose **Mark Packed** under **More ▾** on a competition to mark it and its beers, or set **In This Competition** to Packed on one entry. A competition whose entries are all packed shows as Packed on its own.
- A packed competition leaves the reminders until its Pack & Ship date arrives. Its bottles stay in stock and reserved until you mark it Shipped.
- Both status filters have Packed, and the printed packing list has a step for it.

### Changed

- README: screenshots retaken on 1.9.0.

## 1.8.2 (2026-12-27)

### Security

- Restoring a backup now checks every value and score sheet file, and brings back only the app's own tables. Before, a tampered backup could add a web page posing as a score sheet, put other files from the server into later backups, or stop the app from loading.
- Score sheets open in the browser only when the file really is a PDF, PNG or JPG. Anything else is downloaded.
- Import from URL connects only to the address it checked, so a site can't redirect it to your home network by changing its address in between.
- The CSV export marks text that starts like a formula, so a spreadsheet doesn't run it.

### Fixed

- Upgrading or restoring a database from before beers were shared between competitions now keeps each beer's brewing status. It used to go back to Planned.
- A beer never marked Shipped or Judged is no longer archived when its competition is judged.
- Large score sheet uploads no longer hold up the rest of the app. One upload takes at most 20 files.
- The two copies of the data in a ZIP backup always match, and a failed restore leaves no score sheet files behind.
- The database can be kept in a folder with `#`, `?` or `%` in its name.
- The API returns the same fields when a competition or entry is created as when it is read.

## 1.8.1 (2026-12-22)

### Added

- **[Public hosting guide](docs/hosting.md)** for running the tracker on a rented server, written for people who have never used one. A script you paste into the host's create-server page installs everything, with HTTPS, a password, weekly backups and automatic updates. No domain name is needed.

## 1.8.0 (2026-12-22)

### Added

- **Judge totals.** Record one total per judge when you don't have, or don't want to type in, the full BJCP breakdown. If any section points are filled in, they still set the total. The entry form now starts with two judge rows.
- **Profile links** beside BJCP ID (your BJCP judge record) and MHP Number (the Master Homebrewer Program score sheet page).

Both come from [KNW247's fork](https://github.com/KNW247/homebrew-tracker). Existing databases are upgraded automatically.

### Changed

- README: screenshots retaken on 1.8.0.

## 1.7.2 (2026-12-22)

### Fixed

- The BJCP style list now includes mead (all 17 styles of the 2026 guidelines, M1A to M4F) and cider and perry (all 16 styles of the 2025 guidelines, C1A to C4D).
- It also includes the five 2021 local styles (Appendix B): X1 Dorada Pampeana, X2 IPA Argenta, X3 Italian Grape Ale, X4 Catharina Sour and X5 New Zealand Pilsner.
- The new styles have their own ready-time estimates for the brew-by date.

## 1.7.1 (2026-12-22)

### Fixed

- Results: the **Most medals** tables no longer cut off the Medal Rate and Avg columns on a computer screen. The tables now sit two to a row.

### Changed

- README: screenshots retaken on 1.7.1.

## 1.7.0 (2026-12-21)

### Added

- **Judging.** Mark a competition **I'm judging** and add your judging days. The card shows each day with a **+ Google Calendar** link, and the days appear on the Calendar tab and in the `.ics` calendar feed.
- **Judging only**, for a competition you judge without entering beers: no shipping deadline is needed, and it stays out of your competition counts, shipping dates, beer pickers and Results.

The judging feature comes from [KNW247's fork](https://github.com/KNW247/homebrew-tracker). Existing databases are upgraded automatically.

### Changed

- README: screenshots retaken on 1.7.0.

## 1.6.2 (2026-12-19)

### Changed

- The developer notes (running the tests, building the image, releasing) moved from the README to a new CONTRIBUTING.md. The README is now only about running the app.
- README: all screenshots retaken on 1.6.2.

### Removed

- `start.sh` and `start.bat`, the non-Docker start scripts. Docker is the supported install.

## 1.6.1 (2026-12-19)

### Changed

- `compose.yml` replaces `docker-compose.yml` and `docker-compose.example.yml`; it runs the published image, so `docker compose up -d` works without `-f`.
- README: Docker install only pulls the published image; update and build-it-yourself steps removed (a build note stays for developers).
- README: the install-without-Docker (start script) instructions are removed; Docker is the supported install.
- README: a Releasing section explaining how a release publishes the Docker image, and a note that GitHub Actions runs the tests and builds both platforms on every pull request.
- README: all screenshots retaken on 1.6.1.

## 1.6.0 (2026-12-19)

### Added

- **Ready-made Docker image.** Every release is now published to the GitHub Container Registry as `ghcr.io/nicatempleton/homebrew-tracker`, for amd64 and arm64 (Raspberry Pi 4/5, Apple Silicon). Tags: the exact version (`1.6.0`), the minor version (`1.6`), the major version (`1`) and `latest`. You no longer need to download the code or build anything to run the app with Docker.
- **OCI image labels.** The image carries the standard `org.opencontainers.image.*` labels: title, description, authors, source, documentation, license, version, commit and build date. The license text is included at `/app/LICENSE`.
- A GitHub Actions workflow (`.github/workflows/docker-image.yml`) runs the tests and builds both platforms on every pull request, and publishes the image when a release tag is pushed. It stops a release whose tag doesn't match the app's version.
- `IMAGE_TAG` setting in `.env` to stay on one version.

### Changed

- `docker-compose.example.yml` runs the published image instead of building it. Start it with `up -d`, and update with `pull` then `up -d`. Building from the source code is still one commented line away.
- README: Docker install no longer needs the code, plus update steps, a `docker run` one-liner and how to build it yourself.
- The image declares `/app/data` and `/app/uploads` as volumes.

## 1.5.0 (2026-12-19)

### Added

- **Archived competitions.** A judged competition is archived on its own 14 days after judging once every beer in it has a score or placing. One still missing results stays until you archive it. **Archive** and **Unarchive** in a competition's **More ▾** menu set it by hand. Archived competitions are hidden from the Competitions tab and the competition pickers, but their results still count on the Results tab and in the calendar. **Show archived** on the Competitions tab lists them after your open competitions, grouped by year with the newest first. Each year shows its competitions, entries and medals, and folds shut with a click. Adding a beer to a competition brings it back.
- `PUT /api/competitions/{id}/archive` with `{"mode": "archived" | "active" | "auto"}`. Competitions in the API now include `archived`, `archive_reason` and `archive_mode`.

### Changed

- The database gains a `competitions.archive_mode` column, added automatically on start. Existing data is kept.
- README: all screenshots retaken on 1.5.0. The Competitions tab screenshot shows archived competitions grouped by year.

## 1.4.1 (2026-12-19)

### Changed

- README: all screenshots retaken on 1.4.0. The Beers tab screenshot shows batches grouped under their beer, an archived batch and the Show archived box.

## 1.4.0 (2026-12-19)

### Added

- **Archived beers.** A beer is archived on its own once every competition it is in is judged, or once its counted bottles are gone with none still needed. **Archive** and **Unarchive** buttons set it by hand. Archived beers are hidden from the Beers tab and the beer pickers, but still count in Results and the batch comparison. **Show archived** on the Beers tab lists them. Entering a beer in a new competition brings it back.
- **Batches grouped by beer.** On the Beers tab, batches with the same name share one row that opens to show each batch. The row totals entries, medals and bottles, and shows the best score.
- `PUT /api/beers/{id}/archive` with `{"mode": "archived" | "active" | "auto"}`. Beers in the API now include `archived`, `archive_reason` and `archive_mode`.

### Changed

- The database gains a `beers.archive_mode` column, added automatically on start. Existing data is kept.

## 1.3.1 (2026-12-18)

### Changed

- The Help guide has a new section on the footer: the version, release notes, issue tracker and changelog links.
- README: refreshed screenshots showing the current interface (More ▾ menu, hidden costs, footer), features list updated for printable lists, hidden costs, restore and the footer, and new Support and License section.

## 1.3.0 (2026-12-18)

### Added

- A footer at the bottom of every page with the app version (linked to its release notes), who made it, the GPL-3.0 license, and links to the source on GitHub, the issue tracker, this changelog and Help. It is hidden when printing.
- `/api/health` and `/api/dashboard` now report the app version. The version lives in one place, `app/__init__.py`.

## 1.2.0 (2026-12-17)

### Added

- **Restore** in Export & Backup: replace all data from a .zip backup or a .json export. The current database is kept first as `before-restore-<date>-<time>.db` in the data folder.
- Printable **Bottling list** and **Packing list** for each competition, under **More ▾** on its card.
- **Print Lists…** on the Beers tab: an all-beers bottling list and an itemized shipping list (one tick box per bottle) for the competitions you choose. Ones marked Entered or Paid are chosen for you.
- Marking a competition Shipped or Judged asks whether to mark its beers the same way.
- Costs (fees, shipping, money spent, cost per medal) are hidden behind spoilers until you click one.

### Changed

- Competition cards show only **+ Add Beers** and **Edit**. Status changes, printable lists, Remove All Beers and Delete are in the **More ▾** menu.

### Fixed

- The Export & Backup dialog no longer overflows: the calendar link wraps and its two buttons fit.

## 1.1.1 (2026-12-16)

### Fixed

- The judge score table no longer cuts off the Overall column.

## 1.1.0 (2026-12-16)

Existing databases upgrade on their own the first time the new version starts. Make a backup first, as always.

### Added

- **Entered** and **Paid** status for each competition, with a Not Paid reminder.
- Entry fee, bottles per entry and shipping cost on competitions, filled in by the importer where the site lists them.
- Bottle inventory: bottles packaged per beer, reserved for upcoming competitions and free to enter, on the Beers tab.
- Brew-by dates from the earliest ship date and the style's ready time, with late beers flagged.
- Overdue safety net: competitions past their judging date that were never marked Shipped or Judged are flagged for you to mark.
- A unique batch number for each beer, taken from existing batch notes when upgrading.
- Separate category place (1st to 3rd) and Best of Show place (1st to 3rd, or HM 1st to 3rd) for each entry.
- BJCP score breakdowns: each judge's aroma, appearance, flavor, mouthfeel and overall points, with their average as the score.
- **Results** tab: medals, medal rate, average score, spending and cost per medal, score trend, most medals by beer, style and competition, average score by style, BJCP section averages and batch comparison.
- Brewer **Profile** with click-to-copy fields for registration forms.
- Calendar feed at `/api/calendar.ics`.
- Built-in **Help** guide (`/guide`), also in [app/docs/user-guide.md](app/docs/user-guide.md).
- Delete any beer, and **Delete All Beers**.

### Changed

- The single award field is now the category place plus the Best of Show place. Older awards are carried over.

### Removed

- The Recipe field.

## 1.0.0 (2026-12-15)

First public release.
