#!/bin/bash
# Starts the lab domain and writes the settings the tool needs to lab/env.
set -euo pipefail
cd "$(dirname "$0")"
# New passwords every time, so there's nothing to leak.
export ADMIN_PASSWORD="$(openssl rand -hex 12)Aa1!" TOOL_PASSWORD="$(openssl rand -hex 12)Aa1!"
docker compose down -v >/dev/null 2>&1 || true
docker compose up -d --build --wait
docker compose cp dc1:/var/lib/samba/private/tls/ca.pem ca.pem
cat > env <<EOF
AD_HOST=dc1.lab.test
AD_PORT=6360
AD_BASE=DC=lab,DC=test
AD_USER=svc-staffchanges@lab.test
AD_PASSWORD=$TOOL_PASSWORD
AD_CA_FILE=lab/ca.pem
EOF
