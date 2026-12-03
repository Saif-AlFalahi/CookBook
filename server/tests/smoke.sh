#!/bin/sh
# Read-only checks against a deployed site:  sh smoke.sh https://HOST [TOKEN]
B=${1:?base url}; T=$2; f=0
chk(){ [ "$2" = "$3" ] && echo "PASS $1" || { echo "FAIL $1 (got $3, want $2)"; f=1; }; }
code(){ curl -s -o /dev/null -w '%{http_code}' "$@"; }
chk "health open" 200 "$(code $B/api/health)"
chk "no token rejected" 401 "$(code $B/api/notebook)"
chk "wrong token rejected" 401 "$(code -H 'Authorization: Bearer wrong' $B/api/notebook)"
for p in notebook.db notebook.db-wal token.sha256 backups/ server/app.py server/ctl.py .git/config .git/HEAD var/lib/littlebylittle/notebook.db; do chk "/$p not reachable" 404 "$(code $B/$p)"; done
chk "http redirects to https" 301 "$(code $(echo $B | sed 's/^https/http/'))"
[ -n "$T" ] && chk "right token accepted" 200 "$(code -H "Authorization: Bearer $T" $B/api/notebook)"
exit $f
