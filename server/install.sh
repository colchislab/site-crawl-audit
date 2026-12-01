#!/usr/bin/env bash
# Site Crawl Audit API installer (Ubuntu/Debian + nginx). Run as root:
#   curl -fsSL https://raw.githubusercontent.com/colchislab/site-crawl-audit/main/server/install.sh | bash -s -- check.example.com
# Arg 1 = the nginx server_name that should serve /crawl-api/ (an existing HTTPS vhost).
set -euo pipefail
VHOST="${1:?usage: install.sh <existing nginx server_name, e.g. check.example.com>}"
REPO="https://raw.githubusercontent.com/colchislab/site-crawl-audit/${REF:-main}"  # REF=<commit> pins every file
APP=/opt/crawl-audit; DATA=/var/lib/crawl-audit; ENVF=/etc/crawl-audit.env
echo "== 1/6 files"
mkdir -p "$APP/bin" "$DATA"
for f in server/crawl_api.py server/analyze.py server/i18n.py server/report_html.py summarize.py; do curl -fsSL "$REPO/$f" -o "$APP/$(basename $f)"; done
python3 -c 'import sys; assert sys.version_info >= (3, 9), "python 3.9+ needed"'
echo "== 2/6 SiteOne Crawler (Linux $(uname -m), latest release)"
# remove a binary built for another CPU (e.g. x64 on an ARM server)
if [ -x "$APP/bin/siteone-crawler" ] && ! "$APP/bin/siteone-crawler" --version >/dev/null 2>&1; then rm -f "$APP/bin/siteone-crawler"; fi
if [ ! -x "$APP/bin/siteone-crawler" ]; then
  case "$(uname -m)" in aarch64|arm64) ARCH=arm64;; x86_64|amd64) ARCH=x64;; *) echo "unsupported CPU $(uname -m)"; exit 1;; esac
  URL=$(curl -fsSL https://api.github.com/repos/janreges/siteone-crawler/releases/latest | ARCH=$ARCH python3 -c '
import json,sys,re,os
arch=os.environ["ARCH"]
a=[x["browser_download_url"] for x in json.load(sys.stdin)["assets"]]
c=[u for u in a if re.search(r"-linux-"+arch+r"\.tar\.gz$",u)]
print((c or [""])[0])')
  [ -n "$URL" ] || { echo "No Linux x64 asset found; download it by hand into $APP/bin/"; exit 1; }
  T=$(mktemp -d); curl -fsSL "$URL" -o "$T/pkg"
  case "$URL" in *.zip) (cd "$T" && python3 -m zipfile -e pkg x);; *.tar.gz|*.tgz) mkdir "$T/x" && tar -xzf "$T/pkg" -C "$T/x";; *) mkdir "$T/x" && cp "$T/pkg" "$T/x/siteone-crawler";; esac
  BIN=$(find "$T/x" -type f -name 'siteone-crawler*' ! -name '*.exe' | head -1)
  [ -n "$BIN" ] || { echo "binary not found in $URL"; exit 1; }
  # keep the whole release folder (some builds ship helper files next to the binary)
  cp -r "$(dirname "$BIN")"/. "$APP/bin/"; mv -f "$APP/bin/$(basename "$BIN")" "$APP/bin/siteone-crawler" 2>/dev/null || true
  chmod +x "$APP/bin/siteone-crawler"; rm -rf "$T"
fi
"$APP/bin/siteone-crawler" --version 2>/dev/null | head -2 || true
echo "== 3/6 user, env"
id crawlaudit >/dev/null 2>&1 || useradd --system --home "$DATA" --shell /usr/sbin/nologin crawlaudit
chown -R crawlaudit:crawlaudit "$DATA"
if [ ! -f "$ENVF" ]; then
  cat > "$ENVF" <<ENV
# Site Crawl Audit API settings
MAX_PAGES=500
CRAWL_TIMEOUT=600
IP_DAILY=1
GLOBAL_DAILY=150
KEEP_DAYS=30
ALLOWED_ORIGINS=https://colchislab.com,https://www.colchislab.com
PAGE_URL=https://colchislab.com/full-site-audit/
IP_SALT=$(head -c 24 /dev/urandom | base64 | tr -dc A-Za-z0-9)
PAGE_URL_KA=https://colchislab.com/ka/saitis-sruli-auditi/
# Optional: email the report to the visitor automatically (SMTP over SSL on 465, or STARTTLS on 587).
# Google Workspace / Gmail: SMTP_HOST=smtp.gmail.com, SMTP_PORT=465, SMTP_USER=your full address,
# SMTP_PASS=a Google app password (myaccount.google.com/apppasswords, needs 2-Step Verification).
# Test without an audit:  python3 /opt/crawl-audit/crawl_api.py --test-email you@example.com
# SMTP_HOST=
# SMTP_PORT=465
# SMTP_USER=
# SMTP_PASS=
# SMTP_FROM=Your Name <you@example.com>
# NOTIFY_TO=you@example.com
ENV
  chmod 600 "$ENVF"
fi
# upgrades: one audit per visitor IP per day; our own sites may be re-run (OWN_DOMAINS, max OWN_DAILY/day)
sed -i 's/^IP_DAILY=.*/IP_DAILY=1/' "$ENVF"
grep -q '^OWN_DOMAINS=' "$ENVF" || echo "OWN_DOMAINS=${OWN_DOMAINS:-colchislab.com,squarecosts.com,datvale.ge,sportinfo.ge}" >> "$ENVF"
grep -q '^OWN_DAILY=' "$ENVF" || echo "OWN_DAILY=3" >> "$ENVF"
grep -q '^PAGE_URL_KA=' "$ENVF" || echo "PAGE_URL_KA=${PAGE_URL_KA:-https://colchislab.com/ka/saitis-sruli-auditi/}" >> "$ENVF"
rm -rf "$APP/__pycache__"
echo "== 4/6 systemd"
cat > /etc/systemd/system/crawl-audit.service <<UNIT
[Unit]
Description=Site Crawl Audit API
After=network-online.target
[Service]
User=crawlaudit
EnvironmentFile=$ENVF
Environment=DATA_DIR=$DATA
WorkingDirectory=$DATA
ExecStart=/usr/bin/python3 $APP/crawl_api.py
Restart=always
RestartSec=5
Nice=10
CPUQuota=60%
MemoryMax=768M
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$DATA
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload; systemctl enable --now crawl-audit; systemctl restart crawl-audit
echo "== 5/6 nginx"
cat > /etc/nginx/conf.d/crawl-api-zone.conf <<'NG'
map $http_cf_connecting_ip $crawl_client_ip { "" $remote_addr; default $http_cf_connecting_ip; }
limit_req_zone $crawl_client_ip zone=crawlapi:10m rate=60r/m;
NG
mkdir -p /etc/nginx/snippets
cat > /etc/nginx/snippets/crawl-api.conf <<'NG'
location /crawl-api/ {
    limit_req zone=crawlapi burst=30 nodelay;
    limit_req_status 429;
    client_max_body_size 16k;
    proxy_pass http://127.0.0.1:8787/;
    proxy_set_header X-Real-IP $crawl_client_ip;
    proxy_set_header Host $host;
    proxy_read_timeout 30s;
}
NG
CONF=$(grep -RlE "server_name[^;]*\b${VHOST//./\\.}\b" /etc/nginx/sites-enabled /etc/nginx/conf.d 2>/dev/null | head -1 || true)
[ -n "$CONF" ] || { echo "!! No nginx file with server_name $VHOST. Add 'include snippets/crawl-api.conf;' inside its server { } by hand."; exit 1; }
CONF=$(readlink -f "$CONF")
if ! grep -q "snippets/crawl-api.conf" "$CONF"; then
  BAK="/root/$(basename "$CONF").bak-crawl-audit-$(date +%s)"; cp "$CONF" "$BAK"; echo "backup: $BAK"
  python3 - "$CONF" "$VHOST" <<'PY'
import re,sys
p,host=sys.argv[1],sys.argv[2]; s=open(p).read()
pat=re.compile(r"(server_name[^;]*\b"+re.escape(host)+r"\b[^;]*;)")
s=pat.sub(r"\1\n    include snippets/crawl-api.conf;",s)
open(p,"w").write(s)
PY
fi
echo "edited: $CONF"; grep -n "crawl-api" "$CONF"
if nginx -t; then systemctl reload nginx; else echo "!! nginx test failed, restoring"; cp "$BAK" "$CONF"; nginx -t && systemctl reload nginx; exit 1; fi
echo "== 6/6 check"
sleep 2
curl -s http://127.0.0.1:8787/health; echo
curl -s "https://$VHOST/crawl-api/health" --resolve "$VHOST:443:127.0.0.1" -k; echo
echo "Done. Logs: journalctl -u crawl-audit -f"
