# Little by Little sync server

Single-user sync for the notebook. Stdlib-only Python 3 + SQLite, no dependencies. nginx serves the static site and proxies `/api/` (same origin, no CORS). The app listens on `127.0.0.1:8787` only.

```
/opt/littlebylittle/repo        git clone of this repo (served as the site; auto-updated)
/var/lib/littlebylittle         notebook.db, token.sha256 (hash only), backups/   (not under the web root)
```

## API (Bearer token on everything except health)
- `GET /api/health` -> `{ok:true}`
- `GET /api/notebook` -> `{db, version, updatedAt}` (`db:null, version:0` while empty)
- `PUT /api/notebook` `{db, baseVersion}` -> `{version, updatedAt}`; `409` + the server copy if `baseVersion` is older than the server version.
- 10 failed auth attempts per 5 min per IP -> `429`. Headers and bodies are never logged.
- The last 50 versions are kept in the `history` table.

## Setup (Ubuntu 24.04, as root)
```
git clone https://github.com/Saif-AlFalahi/CookBook.git /tmp/cb && HOST=89-117-49-67.sslip.io bash /tmp/cb/server/setup.sh
```
`setup.sh` installs certbot, creates the non-root `lbl` user, the systemd units (API with auto-restart, daily backup timer, 1-minute deploy timer), the nginx vhost, a Let's Encrypt cert, and the firewall (22/80/443 + tailscale/docker interfaces). Caddy is not used because nginx already owns 80/443 on this VPS. Any hostname pointing at the server works for `HOST` (a DuckDNS name, or a real domain with an A record); `sslip.io` names need no account.

## Token (create / rotate)
```
sudo -u lbl env LBL_DATA=/var/lib/littlebylittle python3 /opt/littlebylittle/repo/server/ctl.py token
```
Prints a new token once and stores only its SHA-256. The old token stops working immediately. Paste the new one into Settings > Sync on each device.

## Label scanning
Free and on this server: `ocr.py` runs in its own venv `/opt/littlebylittle/ocr`, created by `setup.sh`. After changing `ocr-requirements.txt`: `/opt/littlebylittle/ocr/bin/pip install --only-binary :all: -r /opt/littlebylittle/repo/server/ocr-requirements.txt`. Photos are not stored or sent anywhere; only a barcode number goes to Open Food Facts.

## Deploy
Merging to `main` is enough: `lbl-deploy.timer` runs `/usr/local/sbin/lbl-deploy` every minute (fetch, hard reset to `origin/main`, restart the API if `server/` changed). The deploy script is a root-owned copy, so a push cannot change what root runs; re-run `setup.sh` after changing it.

## Backups and restore
- Daily 03:30, 14 kept in `/var/lib/littlebylittle/backups/` (`lbl-backup.timer`). Manual: `sudo -u lbl env LBL_DATA=/var/lib/littlebylittle python3 /opt/littlebylittle/repo/server/ctl.py backup`
- **Restore (one command, as root):** `python3 /opt/littlebylittle/repo/server/ctl.py restore latest` (or a file name from `backups/`). It stops the service, keeps the current DB as `notebook.db.before-restore`, swaps the file in and restarts.
- After a restore, devices that are *ahead* of the server will merge their newer local edits back in (nothing is lost). To force a device to match the server, use Settings > Sync > Restore from server.

## Import an app backup / edit data remotely
- `python3 ctl.py import backup.json` (on the VPS, as `lbl`) loads an app export as a new version; old versions stay in history.
- `server/remote.py get|put` edits the live notebook over the API with the token (used by Claude sessions, see `CLAUDE.md`).

## Roll back a bad sync
```
python3 ctl.py history          # versions + timestamps (last 50)
python3 ctl.py rollback 42      # makes version 42's content live as a new version
```
(run with `sudo -u lbl env LBL_DATA=/var/lib/littlebylittle`). Then on **every** device use Settings > Sync > Restore from server; otherwise a device that still holds the bad data will merge it back, because merging keeps the newest edit per record.

## Tests
- `python server/tests/test_api.py`: auth, 409 conflict, 50-version history, backup/restore/rollback, rate limit.
- `python server/tests/scan_ui.py`: ingredients page and label scanning with a faked answer.
- `python server/tests/e2e.py`: two isolated browser contexts (Playwright): propagation in ~60 s, offline edits on both sides, same-record clash, delete stays deleted, wrong token, 16px/44px sizes. Uses a temp DB. Set `CHROME=<path>` if Playwright's own browser is not installed.
- `sh server/tests/smoke.sh https://HOST [TOKEN]`: read-only checks on the deployed site (wrong token rejected, DB/.git/server files return 404).

## How merging works
Every recipe/product/cooking item gets `updatedAt` when it changes. Per record the newest wins; deletions are stored as tombstones in `db.tombstones` so a deleted recipe is not resurrected. If both devices changed the same recipe since their last sync, the newest is kept and the other becomes "<title> (conflict copy <date>)". Clocks on your devices should be roughly right.
