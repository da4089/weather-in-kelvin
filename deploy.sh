#! /bin/bash
#
# Deploy weatherinkelvin.com.
#
# Everything is copied to a staging folder on the server first.  Nothing
# live changes until the systemd unit passes `systemd-analyze verify` and
# the Python packages install.  After the restart, the app must answer on
# its socket before the nginx config is touched.

set -euo pipefail

WEBHOST=services.0x1.org
SITEHOME=/var/www/weatherinkelvin-com
UNIT=/etc/systemd/system/weatherinkelvin.service
NGINX_CONF=/etc/nginx/sites-available/weatherinkelvin-com.nginx
STAGE=/root/deploy-weatherinkelvin

APP_FILES="app.py requirements.txt favicon.svg site.css site.html site.js"

# shellcheck disable=SC2029  # STAGE is meant to expand locally
ssh root@$WEBHOST "mkdir -p -m 700 $STAGE"
# shellcheck disable=SC2086  # APP_FILES is a list of words
scp -p $APP_FILES etc/weatherinkelvin.service etc/weatherinkelvin-com.nginx root@$WEBHOST:$STAGE/

# ssh joins its arguments into one command line that the server's shell
# splits again, so a single argument containing spaces arrives as several.
# Pass each app file as its own argument instead (no names contain spaces).
# shellcheck disable=SC2086  # APP_FILES is a list of words
ssh root@$WEBHOST bash -s -- "$SITEHOME" "$STAGE" "$UNIT" "$NGINX_CONF" $APP_FILES <<'EOF'
set -euo pipefail
sitehome=$1 stage=$2 unit=$3 nginx_conf=$4
shift 4
if [ $# -eq 0 ]; then
    echo "ERROR: no app files given" >&2
    exit 1
fi

echo "== Checking systemd unit"
if ! systemd-analyze verify "$stage/weatherinkelvin.service"; then
    echo "ERROR: unit file failed verification; nothing changed" >&2
    exit 1
fi

echo "== Installing Python packages"
if ! "$sitehome/venv/bin/pip" install --quiet -r "$stage/requirements.txt"; then
    echo "ERROR: pip install failed; app files and unit not changed" >&2
    exit 1
fi

echo "== Installing app and unit"
for f in "$@"; do
    cp -p "$stage/$f" "$sitehome/$f"
done
echo "Installed: $*"
cp -p "$stage/weatherinkelvin.service" "$unit"
systemctl daemon-reload

echo "== Restarting app"
systemctl restart weatherinkelvin
healthy=no
for _ in $(seq 1 10); do
    sleep 1
    if systemctl is-active --quiet weatherinkelvin; then
        status=$(curl -s -o /dev/null -w '%{http_code}' \
                      --unix-socket /run/weatherinkelvin/gunicorn.sock http://localhost/ || true)
        if [ "$status" = 200 ]; then
            healthy=yes
            break
        fi
    fi
done
if [ "$healthy" != yes ]; then
    echo "ERROR: app not answering after restart; nginx not changed.  Recent log:" >&2
    journalctl -u weatherinkelvin -n 20 --no-pager >&2
    exit 1
fi
echo "App is up."

echo "== Installing nginx config"
cp -p "$nginx_conf" "$nginx_conf.bak"
cp -p "$stage/weatherinkelvin-com.nginx" "$nginx_conf"
if nginx -t; then
    systemctl reload nginx
else
    mv "$nginx_conf.bak" "$nginx_conf"
    echo "ERROR: nginx -t failed; previous config restored, nginx not reloaded" >&2
    exit 1
fi

echo "== Deployed"
EOF
