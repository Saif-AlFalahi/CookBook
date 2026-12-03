#!/bin/sh
# Installed root-owned at /usr/local/sbin/lbl-deploy so a push to the repo cannot change what root runs.
set -e
cd /opt/littlebylittle/repo
g() { runuser -u lbl -- git "$@"; }  # repo is owned by lbl; root git would refuse it
old=$(g rev-parse HEAD)
g fetch -q origin main
g reset -q --hard origin/main
new=$(g rev-parse HEAD)
[ "$old" = "$new" ] && exit 0
echo "deployed $old -> $new"
g diff --name-only "$old" "$new" | grep -q '^server/' && systemctl restart littlebylittle || true
