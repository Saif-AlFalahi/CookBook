#!/bin/bash
# One-time setup on Ubuntu 24.04 as root:  HOST=89-117-49-67.sslip.io bash setup.sh
# Re-runnable. Uses the existing nginx (do not install Caddy next to it: both want 80/443).
set -euo pipefail
: "${HOST:?set HOST, e.g. HOST=89-117-49-67.sslip.io}"
REPO=${REPO:-https://github.com/Saif-AlFalahi/CookBook.git}
apt-get install -y -qq certbot python3-certbot-nginx python3-venv >/dev/null
id lbl >/dev/null 2>&1 || useradd --system --home-dir /opt/littlebylittle --shell /usr/sbin/nologin lbl
mkdir -p /opt/littlebylittle /var/lib/littlebylittle
chown lbl:lbl /opt/littlebylittle; install -d -o lbl -g lbl -m 0750 /var/lib/littlebylittle
[ -d /opt/littlebylittle/repo/.git ] || runuser -u lbl -- git clone -q "$REPO" /opt/littlebylittle/repo
D=/opt/littlebylittle/repo/server/deploy
# Label reader (server/ocr.py): its own venv, so the API itself stays stdlib only.
[ -d /opt/littlebylittle/ocr ] || python3 -m venv /opt/littlebylittle/ocr
/opt/littlebylittle/ocr/bin/pip install -q --only-binary :all: -r /opt/littlebylittle/repo/server/ocr-requirements.txt
install -m 0755 -o root -g root $D/lbl-deploy.sh /usr/local/sbin/lbl-deploy
cp $D/littlebylittle.service $D/lbl-backup.service $D/lbl-backup.timer $D/lbl-deploy.service $D/lbl-deploy.timer /etc/systemd/system/
sed "s/HOST/$HOST/" $D/nginx.conf > /etc/nginx/sites-available/littlebylittle
ln -sf /etc/nginx/sites-available/littlebylittle /etc/nginx/sites-enabled/littlebylittle
nginx -t && systemctl reload nginx
systemctl daemon-reload
systemctl enable --now littlebylittle lbl-backup.timer lbl-deploy.timer
certbot --nginx -d "$HOST" --non-interactive --agree-tos --register-unsafely-without-email --redirect
# Firewall: only 22/80/443 from the internet; tailscale and docker bridges stay reachable so other projects keep working.
ufw allow 22/tcp; ufw allow 80/tcp; ufw allow 443/tcp
ufw allow in on tailscale0; ufw allow in on docker0; ufw allow in on br+
ufw --force enable
echo "Done. Create the token with:  runuser -u lbl -- env LBL_DATA=/var/lib/littlebylittle python3 /opt/littlebylittle/repo/server/ctl.py token"
