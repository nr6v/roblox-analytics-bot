#!/usr/bin/env bash
# Installs (or updates) the bot on an Ubuntu or Debian server, with HTTPS.
#
#   sudo bash deploy/setup.sh bot.yourdomain.com
#
# Run it from the bot's folder, with your .env in it. It's safe to run again: that's how updates go in. The database
# and saved_reports/ are never touched.
#
# What it does: installs Python and Caddy, puts the bot in /opt/analytics-bot under its own user "analyticsbot", runs
# it as a service that starts on boot and restarts if it crashes, and points Caddy (HTTPS, automatic certificate) at it.
set -euo pipefail

DOMAIN="${1:-}"
if ! [[ "$DOMAIN" =~ ^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]]; then
    echo "Usage: sudo bash deploy/setup.sh <the domain pointed at this server, e.g. bot.yourdomain.com>"
    exit 1
fi
if [ "$(id -u)" -ne 0 ]; then
    echo "Run it with sudo."
    exit 1
fi
APP=/opt/analytics-bot
SRC="$(cd "$(dirname "$0")/.." && pwd)"
if [ ! -f "$SRC/.env" ] && [ ! -f "$APP/.env" ]; then
    echo "No .env file: copy .env.example to .env in $SRC and fill it in first."
    exit 1
fi

echo "== Packages"
apt-get update -q
apt-get install -y -q python3 python3-venv rsync curl gnupg debian-keyring debian-archive-keyring apt-transport-https
FRESH_CADDY=no
if ! command -v caddy >/dev/null; then  # the steps from https://caddyserver.com/docs/install
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
        | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
    chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
    apt-get update -q
    apt-get install -y -q caddy
    FRESH_CADDY=yes
fi

echo "== The bot's files ($APP)"
id analyticsbot >/dev/null 2>&1 || useradd --system --home "$APP" --shell /usr/sbin/nologin analyticsbot
mkdir -p "$APP"
rsync -a --exclude '.git' --exclude '.venv' --exclude '*.db' --exclude '*.db-*' --exclude '__pycache__' \
    --exclude 'saved_reports' --exclude 'demo_reports' "$SRC/" "$APP/"
python3 -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install -q --upgrade pip
"$APP/.venv/bin/pip" install -q -r "$APP/requirements.txt"
chown -R analyticsbot:analyticsbot "$APP"
chmod 700 "$APP"
chmod 600 "$APP/.env"

echo "== The service"
cp "$APP/deploy/analytics-bot.service" /etc/systemd/system/analytics-bot.service
systemctl daemon-reload
systemctl enable analytics-bot >/dev/null
systemctl restart analytics-bot

echo "== HTTPS ($DOMAIN)"
CADDYFILE=/etc/caddy/Caddyfile
if [ "$FRESH_CADDY" = yes ]; then
    sed "s/bot.example.com/$DOMAIN/" "$APP/deploy/Caddyfile" > "$CADDYFILE"
elif ! grep -qF "$DOMAIN" "$CADDYFILE" 2>/dev/null; then  # Caddy already serves something here: keep it, add the bot
    [ -f "$CADDYFILE" ] && cp "$CADDYFILE" "$CADDYFILE.before-analytics-bot"
    { echo; sed "s/bot.example.com/$DOMAIN/" "$APP/deploy/Caddyfile"; } >> "$CADDYFILE"
fi
systemctl enable caddy >/dev/null
systemctl restart caddy
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
    ufw allow 80/tcp >/dev/null
    ufw allow 443/tcp >/dev/null
fi

sleep 5
echo
systemctl --no-pager --lines=5 status analytics-bot || true
echo
echo "Done. Check it (the certificate can take a minute the first time):"
echo "  curl https://$DOMAIN/health      -> {\"ok\": true}"
echo "Logs:  journalctl -u analytics-bot -f"
echo "The url for AnalyticsSetup in Roblox:  https://$DOMAIN/events"
