#!/bin/bash
# Sets up Homebrew Competition Tracker on a new Debian or Fedora server, with
# HTTPS, a password and weekly updates. Instructions: docs/hosting.md
#
# Settings, as environment variables:
#   TRACKER_PASSWORD  password to sign in with, 12 characters or more
#   TRACKER_USER      user name to sign in with (default: brewer)
#   TRACKER_TIMEZONE  time zone name (default: America/Los_Angeles)
#   TRACKER_DOMAIN    your own domain name (default: the server's IP address)
#
# It is safe to run again. Settings you leave out stay as they are.
set -euo pipefail
export HOME="${HOME:-/root}"

DIR=/opt/homebrew-tracker
SOURCE="${TRACKER_SOURCE:-https://raw.githubusercontent.com/nicatempleton/homebrew-tracker/main/docs/hosting}"

say() { echo "==> $*"; }

# A new server set up from a wizard has nobody watching, so problems are also
# shown as a web page at the server's address.
fail() {
  echo "Setup stopped: $*" >&2
  if command -v docker >/dev/null && [ ! -f "$DIR/.env" ]; then
    docker rm -f homebrew-tracker-setup-error >/dev/null 2>&1 || true
    docker run -d --name homebrew-tracker-setup-error -p 80:80 caddy:2 \
      caddy respond --listen :80 --body "Homebrew Tracker setup stopped: $*" >/dev/null || true
  fi
  exit 1
}

# Prints a setting saved by an earlier run.
saved() {
  [ -f "$DIR/.env" ] || return 0
  sed -n "s/^$1=//p" "$DIR/.env" | tr -d "'"
}

[ "$(id -u)" = 0 ] || fail "run this as root. Type 'sudo -i', press Enter, then paste the script again."

install_docker() {
  curl -fsSL "${DOCKER_SCRIPT:-https://get.docker.com}" -o /tmp/get-docker.sh && sh /tmp/get-docker.sh
}
if ! docker compose version >/dev/null 2>&1; then
  say "Installing Docker"
  # A new server is often busy updating itself, which blocks other installs.
  for try in 1 2 3 4 5 6; do
    install_docker && break
    [ "$try" -lt 6 ] || fail "Docker could not be installed on this server."
    say "The server is busy. Trying again in 30 seconds"
    sleep 30
  done
fi
if [ -d /run/systemd/system ]; then systemctl enable --now docker; fi
docker rm -f homebrew-tracker-setup-error >/dev/null 2>&1 || true

password="${TRACKER_PASSWORD:-}"
hash="$(saved LOGIN_HASH)"
if [ -n "$password" ]; then
  if [ "$password" = "put-your-password-here" ] || [ "${#password}" -lt 12 ]; then
    fail "choose your own password of 12 characters or more. Delete this server, then create it again with the new password in the script."
  fi
  hash="$(printf '%s\n' "$password" | docker run --rm -i caddy:2 caddy hash-password)"
elif [ -z "$hash" ]; then
  fail "no password was set. Delete this server, then create it again with a password in the script."
fi

user="${TRACKER_USER:-$(saved LOGIN_USER)}"
timezone="${TRACKER_TIMEZONE:-$(saved TZ)}"
key="$(saved CALENDAR_KEY)"
[ -n "$key" ] || key="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"

is_ip() { [[ "$1" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; }
address="${TRACKER_DOMAIN:-$(saved SITE_ADDRESS)}"
if [ -z "$address" ] || is_ip "$address"; then
  address="$(curl -4fsS --retry 5 https://checkip.amazonaws.com || curl -4fsS --retry 5 https://api.ipify.org || true)"
  is_ip "$address" || fail "this server has no public IPv4 address."
fi
if is_ip "$address"; then profile=shortlived; else profile=classic; fi

say "Setting up the tracker at https://$address"
mkdir -p "$DIR/data" "$DIR/uploads" "$DIR/backups"
chown 1000:1000 "$DIR/data" "$DIR/uploads"
chmod 700 "$DIR/backups"
cd "$DIR"
for file in compose.yml Caddyfile update.sh; do
  curl -fsSL --retry 5 "$SOURCE/$file" -o "$file.new" || fail "could not download $file."
  mv "$file.new" "$file"
done
chmod 755 update.sh

(
  umask 077
  cat > .env <<EOF
SITE_ADDRESS=$address
CERT_PROFILE=$profile
LOGIN_USER=${user:-brewer}
LOGIN_HASH='$hash'
CALENDAR_KEY=$key
TZ=${timezone:-America/Los_Angeles}
EOF
)

docker compose pull --quiet
docker compose up -d --force-recreate

if command -v apt-get >/dev/null; then
  say "Turning on automatic security updates"
  if apt-get install -y -qq -o DPkg::Lock::Timeout=300 unattended-upgrades >/dev/null; then
    printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' \
      > /etc/apt/apt.conf.d/20auto-upgrades
  else
    say "Could not turn them on. The tracker still works."
  fi
fi

if [ -d /run/systemd/system ]; then
  say "Turning on weekly updates"
  cat > /etc/systemd/system/homebrew-tracker-update.service <<EOF
[Unit]
Description=Back up and update Homebrew Competition Tracker
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=$DIR/update.sh
EOF
  cat > /etc/systemd/system/homebrew-tracker-update.timer <<EOF
[Unit]
Description=Weekly Homebrew Competition Tracker update

[Timer]
OnCalendar=Mon 04:00
RandomizedDelaySec=2h
Persistent=true

[Install]
WantedBy=timers.target
EOF
  systemctl daemon-reload
  systemctl enable --now homebrew-tracker-update.timer
fi

say "Done. Open https://$address and sign in as ${user:-brewer}. The first visit can take a minute."
