#!/usr/bin/env python3
"""Colchis Lab Full Site Crawl Audit API (runs on our server behind nginx).

Standard library only. One crawl at a time (queue), 1 audit per domain per day, per-IP and global
daily limits, SSRF guard (public hostnames only), progress while crawling, JSON results for the page,
optional email of the full Markdown report (only when SMTP is configured in the env file).

Endpoints (nginx maps https://check.colchislab.com/crawl-api/ -> http://127.0.0.1:8787/):
  POST /audit            {"domain": "...", "website": ""(honeypot), "key": optional ADMIN_KEY}  -> {"id", "status", "cached"}
                         limit: IP_DAILY fresh audits per visitor IP per day; the same IP asking for the same domain again gets its own audit back
  GET  /audit/<id>       -> {"status", "domain", "progress", "queue", "result"?, "error"?}
  POST /audit/<id>/email {"email": "...", "consent": true}             -> {"ok": true}
  GET  /health
Config: environment variables (see crawl-audit.env.example). Addresses (SMTP_FROM, NOTIFY_TO) live only there.
"""
import hashlib, hmac, ipaddress, json, os, re, secrets, shutil, smtplib, socket, sqlite3, ssl
import subprocess, sys, threading, time, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from analyze import analyze  # noqa: E402

E = os.environ.get
DATA = E("DATA_DIR", "/var/lib/crawl-audit")
CRAWLER = E("CRAWLER", os.path.join(HERE, "bin", "siteone-crawler"))
MAX_PAGES = int(E("MAX_PAGES", "500"))
TIMEOUT = int(E("CRAWL_TIMEOUT", "600"))
IP_DAILY = int(E("IP_DAILY", "1"))  # fresh audits per visitor IP per day (any domain)
ADMIN_KEY = E("ADMIN_KEY", "")  # optional: a request with this key skips the daily limits (our own re-runs)
# Our own sites: re-run after fixes without waiting a day; capped per domain so nobody can hammer them.
OWN_DOMAINS = {d.strip().lower().removeprefix("www.") for d in E("OWN_DOMAINS", "").split(",") if d.strip()}
OWN_DAILY = int(E("OWN_DAILY", "3"))
GLOBAL_DAILY = int(E("GLOBAL_DAILY", "150"))
ORIGINS = [o.strip() for o in E("ALLOWED_ORIGINS", "https://colchislab.com,https://www.colchislab.com").split(",") if o.strip()]
SALT = E("IP_SALT", "change-me")
KEEP_DAYS = int(E("KEEP_DAYS", "30"))
PAGE_URL = E("PAGE_URL", "https://colchislab.com/full-site-audit/")
UA = f"Mozilla/5.0 (compatible; ColchisLabSiteAudit/1.0; +{PAGE_URL})"
PORT = int(E("PORT", "8787"))
os.makedirs(DATA, exist_ok=True)
DB = os.path.join(DATA, "audits.sqlite")
lock = threading.Lock()
wake = threading.Event()
HOST_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}$")


def db():
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    return c


with db() as c:
    c.execute("""CREATE TABLE IF NOT EXISTS audits(id TEXT PRIMARY KEY, domain TEXT, day TEXT, ip TEXT, status TEXT,
      progress INTEGER DEFAULT 0, total INTEGER DEFAULT 0, created REAL, started REAL, finished REAL, error TEXT,
      email TEXT, emailed INTEGER DEFAULT 0, result TEXT)""")
    c.execute("CREATE INDEX IF NOT EXISTS d ON audits(domain, day)")
    # a crash or restart leaves 'running' rows behind: requeue them
    c.execute("UPDATE audits SET status='queued', progress=0 WHERE status='running'")


def today():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def norm_domain(s):
    s = (s or "").strip().lower()
    if "://" not in s:
        s = "http://" + s
    try:
        host = (urlparse(s).hostname or "").rstrip(".")
        host = host.encode("idna").decode("ascii")
    except Exception:
        return None
    return host if HOST_RE.match(host) else None


def public_only(host):
    """Resolve and refuse anything that isn't a public internet address (SSRF guard)."""
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError):
        return "We couldn't find that domain in DNS."
    for info in infos:
        if not ipaddress.ip_address(info[4][0]).is_global:
            return "That domain points to a private address."
    return None


def fetch(url, limit=5_000_000, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
        return r.geturl(), r.status, r.headers, r.read(limit)


def same_site(a, b):
    return a.removeprefix("www.") == b.removeprefix("www.")


def sitemap_urls(base, host):
    """robots.txt Sitemap: lines + usual paths; same site only; max 20 files / 50,000 URLs."""
    maps, urls, seen = [], [], set()
    try:
        _, _, _, body = fetch(base + "/robots.txt", 500_000)
        for line in body.decode("utf-8", "replace").splitlines():
            m = re.match(r"\s*sitemap:\s*(\S+)", line, re.I)
            if m:
                maps.append(m.group(1))
    except Exception:
        pass
    maps += [base + p for p in ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml")]
    ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    while maps and len(seen) < 20 and len(urls) < 50_000:
        u = maps.pop(0)
        if u in seen or not same_site((urlparse(u).hostname or "").lower(), host):
            continue
        seen.add(u)
        try:
            _, _, _, body = fetch(u)
            root = ET.fromstring(body)
        except Exception:
            continue
        if root.tag.endswith("sitemapindex"):
            maps += [(e.text or "").strip() for e in root.iter(ns + "loc")]
        elif root.tag.endswith("urlset"):
            urls += [(e.text or "").strip() for e in root.iter(ns + "loc")]
    return urls[:50_000]


def set_row(aid, **kw):
    with lock, db() as c:
        c.execute("UPDATE audits SET " + ",".join(k + "=?" for k in kw) + " WHERE id=?", (*kw.values(), aid))


def run_one(row):
    aid, host = row["id"], row["domain"]
    work = os.path.join(DATA, "runs", aid)
    os.makedirs(work, exist_ok=True)
    set_row(aid, status="running", started=time.time(), total=MAX_PAGES)
    try:
        err = public_only(host)
        if err:
            raise RuntimeError(err)
        # Preflight: follow redirects; allow http->https and www <-> non-www only
        try:
            final, status, headers, body = fetch(f"https://{host}/", 300_000)
        except Exception:
            final, status, headers, body = fetch(f"http://{host}/", 300_000)
        fhost = (urlparse(final).hostname or "").lower()
        if not same_site(fhost, host):
            raise RuntimeError(f"{host} redirects to another domain ({fhost}). Run the audit on {fhost} instead.")
        if headers.get("cf-mitigated") or re.search(rb"Just a moment|challenge-platform", body[:20000]):
            raise RuntimeError("The site's firewall (Cloudflare) blocked our crawler with a challenge, so we couldn't read the pages.")
        if public_only(fhost):
            raise RuntimeError("That domain points to a private address.")
        base = f"{urlparse(final).scheme}://{fhost}"
        with open(os.path.join(work, "sitemap-urls.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(sitemap_urls(base, fhost)))
        args = [CRAWLER, f"--url={base}/", "--workers=2", "--max-reqs-per-sec=4", "--timeout=15",
                f"--user-agent={UA}!", f"--max-visited-urls={MAX_PAGES}", f"--max-queue-length={MAX_PAGES * 4}",
                "--remove-query-params", "--disable-all-assets",
                r"--ignore-regex=/(wp-admin|wp-login|xmlrpc|admin-ajax|\/feed\/|\/embed|\.pdf$|\/wp-json|\/cdn-cgi\/|\/cart|\/checkout|\/my-account)/i",
                "--extra-columns=Title,Description", "--rows-limit=10000", "--timezone=UTC", "--no-cache",
                f"--output-json-file={work}/crawl.json", f"--output-text-file={work}/crawl.txt"]
        p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                             preexec_fn=lambda: os.nice(10))
        t0, last = time.time(), 0
        for line in p.stdout:
            m = re.match(r"\s*(\d+)/(\d+)\s*\|", line)
            if m:
                n = int(m.group(1))
                if n - last >= 5:
                    last = n
                    set_row(aid, progress=n, total=min(MAX_PAGES, max(n, int(m.group(2)))))
            if time.time() - t0 > TIMEOUT:
                p.kill()
                break
        p.wait(timeout=30)
        if not os.path.exists(os.path.join(work, "crawl.json")):
            raise RuntimeError("The crawl did not finish (timeout or the site stopped answering).")
        res = analyze(work, fhost)
        res["cap"] = MAX_PAGES
        try:  # Markdown report for email (generic summarize.py in the same folder)
            subprocess.run([sys.executable, "-I", os.path.join(HERE, "summarize.py"), work, os.path.join(work, "AUDIT-REPORT.md")],
                           timeout=120, check=False, capture_output=True)
        except Exception:
            pass
        mdp = os.path.join(work, "AUDIT-REPORT.md")
        if os.path.exists(mdp):
            md = open(mdp, encoding="utf-8").read().split("\n", 1)
            open(mdp, "w", encoding="utf-8").write(f"# Site audit: {fhost} ({today()})\n" + (md[1] if len(md) > 1 else ""))
        try:
            os.remove(os.path.join(work, "crawl.txt"))
        except OSError:
            pass
        set_row(aid, status="done", finished=time.time(), progress=res.get("pages", 0), result=json.dumps(res))
        maybe_email(aid)
    except Exception as e:  # noqa: BLE001
        set_row(aid, status="failed", finished=time.time(), error=str(e)[:300] or "Unexpected error")


def maybe_email(aid):
    """Send the full report to the visitor (Bcc us). Only when SMTP_* is set in the env file."""
    host = E("SMTP_HOST")
    if not host:
        return
    with lock, db() as c:
        r = c.execute("SELECT * FROM audits WHERE id=?", (aid,)).fetchone()
    if not r or not r["email"] or r["emailed"] or r["status"] != "done":
        return
    md_path = os.path.join(DATA, "runs", aid, "AUDIT-REPORT.md")
    md = open(md_path, encoding="utf-8").read() if os.path.exists(md_path) else "(report missing)"
    msg = EmailMessage()
    msg["From"] = E("SMTP_FROM", "")
    msg["To"] = r["email"]
    if E("NOTIFY_TO"):
        msg["Bcc"] = E("NOTIFY_TO")
        msg["Reply-To"] = E("NOTIFY_TO")
    msg["Subject"] = f"Your full site audit: {r['domain']}"
    msg.set_content(f"Hi,\n\nHere is the full crawl audit for {r['domain']} (attached as a Markdown file; it opens in any text editor).\n"
                    f"Results page: {PAGE_URL}?id={aid}\n\nWant a hand fixing anything? Just reply to this email.\n\nColchis Lab\n{PAGE_URL}\n")
    msg.add_attachment(md.encode("utf-8"), maintype="text", subtype="markdown", filename=f"site-audit-{r['domain']}.md")
    try:
        with smtplib.SMTP_SSL(host, int(E("SMTP_PORT", "465")), timeout=30) as s:
            s.login(E("SMTP_USER", ""), E("SMTP_PASS", ""))
            s.send_message(msg)
        set_row(aid, emailed=1)
    except Exception as e:  # noqa: BLE001
        set_row(aid, error=("email failed: " + str(e))[:300])


def cleanup():
    cutoff = time.time() - KEEP_DAYS * 86400
    with lock, db() as c:
        old = [r["id"] for r in c.execute("SELECT id FROM audits WHERE created < ?", (cutoff,))]
        c.execute("DELETE FROM audits WHERE created < ?", (cutoff,))
    for aid in old:
        shutil.rmtree(os.path.join(DATA, "runs", aid), ignore_errors=True)


def worker():
    last_clean = 0
    while True:
        if time.time() - last_clean > 3600:
            cleanup()
            last_clean = time.time()
        with lock, db() as c:
            row = c.execute("SELECT * FROM audits WHERE status='queued' ORDER BY created LIMIT 1").fetchone()
        if row:
            run_one(row)
        else:
            wake.wait(15)
            wake.clear()


def public_view(r):
    out = {"id": r["id"], "domain": r["domain"], "status": r["status"], "progress": r["progress"], "total": r["total"] or MAX_PAGES,
           "emailRequested": bool(r["email"]), "emailed": bool(r["emailed"]), "smtp": bool(E("SMTP_HOST"))}
    if r["status"] == "queued":
        with db() as c:
            out["queue"] = c.execute("SELECT COUNT(*) FROM audits WHERE status IN ('queued','running') AND created < ?", (r["created"],)).fetchone()[0]
    if r["status"] == "done" and r["result"]:
        out["result"] = json.loads(r["result"])
        out["finished"] = datetime.fromtimestamp(r["finished"], timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if r["status"] == "failed":
        out["error"] = r["error"]
    return out


class H(BaseHTTPRequestHandler):
    server_version = "crawl-audit"

    def log_message(self, fmt, *a):
        pass

    def cors(self):
        o = self.headers.get("Origin", "")
        if o in ORIGINS:
            self.send_header("Access-Control-Allow-Origin", o)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.cors()
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        n = min(int(self.headers.get("Content-Length") or 0), 10_000)
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return {}

    def ip(self):
        raw = self.headers.get("X-Real-IP") or self.client_address[0]
        return hashlib.sha256((SALT + raw).encode()).hexdigest()[:24]

    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.end_headers()

    def parts(self):
        return [p for p in urlparse(self.path).path.split("/") if p and p != "crawl-api"]

    def do_GET(self):
        pp = self.parts()
        if pp == ["health"]:
            with db() as c:
                q = c.execute("SELECT COUNT(*) FROM audits WHERE status IN ('queued','running')").fetchone()[0]
            return self.send(200, {"ok": True, "queue": q, "crawler": os.path.exists(CRAWLER), "maxPages": MAX_PAGES})
        if len(pp) == 3 and pp[0] == "audit" and pp[2] == "report.md" and re.fullmatch(r"[A-Za-z0-9_-]{16,40}", pp[1]):
            mdp = os.path.join(DATA, "runs", pp[1], "AUDIT-REPORT.md")
            if not os.path.exists(mdp):
                return self.send(404, {"error": "Not found"})
            b = open(mdp, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "text/markdown; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="site-audit-{pp[1][:8]}.md"')
            self.send_header("X-Robots-Tag", "noindex")
            self.cors()
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            return self.wfile.write(b)
        if len(pp) == 2 and pp[0] == "audit" and re.fullmatch(r"[A-Za-z0-9_-]{16,40}", pp[1]):
            with db() as c:
                r = c.execute("SELECT * FROM audits WHERE id=?", (pp[1],)).fetchone()
            return self.send(200, public_view(r)) if r else self.send(404, {"error": "Not found"})
        self.send(404, {"error": "Not found"})

    def do_POST(self):
        pp = self.parts()
        b = self.body()
        if pp == ["audit"]:
            if b.get("website"):  # honeypot
                return self.send(200, {"id": secrets.token_urlsafe(16), "status": "queued"})
            host = norm_domain(b.get("domain"))
            if not host:
                return self.send(400, {"error": "Please enter a domain like example.com"})
            if host.endswith((".local", ".internal", ".localhost", ".test", ".invalid", ".example")):
                return self.send(400, {"error": "Please enter a public website."})
            day, ip = today(), self.ip()
            key = host.removeprefix("www.")
            admin = bool(ADMIN_KEY) and hmac.compare_digest(str(b.get("key") or ""), ADMIN_KEY)
            if not admin and key in OWN_DOMAINS:
                with lock, db() as c:
                    n = c.execute("SELECT COUNT(*) FROM audits WHERE (domain=? OR domain=?) AND day=?", (key, "www." + key, day)).fetchone()[0]
                if n >= OWN_DAILY:
                    return self.send(429, {"error": "This site was already audited several times today. Try again tomorrow."})
                admin = True
            if not admin:
                with lock, db() as c:
                    mine = c.execute("SELECT * FROM audits WHERE ip=? AND day=? AND status!='failed' ORDER BY created DESC", (ip, day)).fetchall()
                    mine = [r for r in mine if r["domain"].removeprefix("www.") not in OWN_DOMAINS]  # our own re-runs don't count
                    same = [r for r in mine if r["domain"].removeprefix("www.") == key]
                    if same:  # a reload or second click: show this visitor's audit from today again
                        return self.send(200, {"id": same[0]["id"], "status": same[0]["status"], "cached": True})
                    if len(mine) >= IP_DAILY:
                        return self.send(429, {"error": "You can run one full-site audit per day. Come back tomorrow, or contact us and we'll run it for you."})
                    if c.execute("SELECT COUNT(*) FROM audits WHERE day=?", (day,)).fetchone()[0] >= GLOBAL_DAILY:
                        return self.send(429, {"error": "We've hit today's audit limit. Please try again tomorrow."})
            err = public_only(host)
            if err:
                return self.send(400, {"error": err})
            aid = secrets.token_urlsafe(16)
            with lock, db() as c:
                c.execute("INSERT INTO audits(id,domain,day,ip,status,created,total) VALUES(?,?,?,?,?,?,?)",
                          (aid, host, day, ip, "queued", time.time(), MAX_PAGES))
            wake.set()
            return self.send(200, {"id": aid, "status": "queued", "cached": False})
        if len(pp) == 3 and pp[0] == "audit" and pp[2] == "email":
            em = (b.get("email") or "").strip()[:200]
            if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]{2,}", em) or not b.get("consent"):
                return self.send(400, {"error": "Please enter a valid email and tick the box."})
            with lock, db() as c:
                if not c.execute("SELECT id FROM audits WHERE id=?", (pp[1],)).fetchone():
                    return self.send(404, {"error": "Not found"})
                c.execute("UPDATE audits SET email=? WHERE id=?", (em, pp[1]))
            threading.Thread(target=maybe_email, args=(pp[1],), daemon=True).start()
            return self.send(200, {"ok": True, "smtp": bool(E("SMTP_HOST"))})
        self.send(404, {"error": "Not found"})


if __name__ == "__main__":
    threading.Thread(target=worker, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
