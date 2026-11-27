#! /bin/bash

set -euo pipefail

WEBHOST=services.0x1.org
SITEHOME=/var/www/weatherinkelvin-com

scp -p app.py requirements.txt search.svg site.css site.html site.js root@$WEBHOST:$SITEHOME/
ssh root@$WEBHOST "$SITEHOME/venv/bin/pip install --quiet -r $SITEHOME/requirements.txt && systemctl restart weatherinkelvin"
