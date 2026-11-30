# Site Crawl Audit API (server)

The online version behind [colchislab.com/full-site-audit](https://colchislab.com/full-site-audit/): a visitor types a domain,
the server crawls up to 500 pages with SiteOne Crawler, and the page shows the results.

- `crawl_api.py`: small HTTP API (Python standard library). One crawl at a time, 1 audit per domain per day,
  per-IP and global daily limits, public-address-only guard, progress, results JSON, optional email of the full report.
- `analyze.py`: turns `crawl.json` + sitemap URLs into a prioritised "fix first / safe to ignore / already good" JSON.
- `install.sh`: installs it on Ubuntu/Debian with nginx and systemd, behind an existing HTTPS vhost at `/crawl-api/`.

```bash
curl -fsSL https://raw.githubusercontent.com/colchislab/site-crawl-audit/main/server/install.sh | sudo bash -s -- your-vhost.example.com
```

Settings live in `/etc/crawl-audit.env` (page limit, daily limits, allowed page origins, optional SMTP).

API: `POST /crawl-api/audit {"domain"}`, `GET /crawl-api/audit/<id>`, `GET /crawl-api/audit/<id>/report.md`,
`POST /crawl-api/audit/<id>/email {"email","consent":true}`, `GET /crawl-api/health`.

`wordpress-page.html` is the page we run on colchislab.com (one WordPress Custom HTML block; `%%W3F_KEY%%` is a Web3Forms key for the lead notice).
