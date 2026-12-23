#!/bin/bash
# Backs up the tracker's data, then updates the tracker and Caddy.
# install.sh runs this every week.
set -euo pipefail
cd "$(dirname "$0")"

docker compose pull --quiet

# Start the tracker again even if the backup fails, for example on a full disk.
trap 'docker compose up -d' EXIT
docker compose stop homebrew-tracker
umask 077
tar -czf backups/new.tar.gz data uploads
mv backups/new.tar.gz "backups/tracker-$(date +%Y%m%d-%H%M%S).tar.gz"

# Keep the last four backups.
find backups -name 'tracker-*.tar.gz' | sort -r | tail -n +5 | xargs -r rm --
docker image prune -f >/dev/null
