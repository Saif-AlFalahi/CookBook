#!/bin/sh
# Installed root-owned at /usr/local/sbin/lbl-deploy so a push to the repo cannot change what root runs.
set -e
cd /opt/littlebylittle/repo
old=$(git rev-parse HEAD)
runuser -u lbl -- git fetch -q origin main
runuser -u lbl -- git reset -q --hard origin/main
new=$(git rev-parse HEAD)
[ "$old" = "$new" ] && exit 0
echo "deployed $old -> $new"
git diff --name-only "$old" "$new" | grep -q '^server/' && systemctl restart littlebylittle || true
