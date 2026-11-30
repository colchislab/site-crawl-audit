#!/usr/bin/env python3
"""Turn a SiteOne Crawler crawl.json (+ sitemap-urls.txt) into the JSON the web page shows.

Usage: python3 analyze.py <folder> [domain]   -> prints JSON
Standard library only. Same logic as summarize.py (Markdown report), shaped for the browser:
scores, totals, a prioritised "fix this" list with plain-English advice, and a "safe to ignore" list.
"""
import json, os, re, sys
from collections import Counter
from urllib.parse import urlparse

# aplCode from SiteOne summary -> (priority 1..3 or 0 = ignore, plain-English title, advice)
ADVICE = {
    "404": (1, "Broken internal links", "Pages link to URLs that return 404. Fix or remove those links."),
    "pages-with-multiple-h1": (2, "Pages with more than one H1", "Keep one <h1> per page (the main topic); turn the others into <h2>."),
    "redirects": (3, "Internal links that go through a redirect", "Point the links straight at the final URL. Each hop wastes crawl budget and a little speed."),
    "pages-with-skipped-heading-levels": (2, "Headings skip levels (e.g. H1 then H3)", "Usually one template element (menu, sidebar, TOC title) uses <h3>/<h4> for styling. Change it to a <p> or <span> with the same CSS and the whole site is fixed."),
    "pages-with-non-clickable-phone-numbers": (2, "Phone numbers you can't tap", "Wrap phone numbers in <a href=\"tel:+...\">. On mobile that is a direct call button, often your best lead source."),
    "pages-without-form-labels": (3, "Form fields without labels", "Give every input a <label for> or aria-label. Screen readers and Google's form understanding both need it."),
    "pages-without-aria-labels": (3, "Icon-only links or buttons without a name", "Add aria-label to icon buttons (search, menu, social icons)."),
    "pages-without-main-landmark": (3, "Pages without a <main> element", "Wrap the main content in <main>. Small accessibility win."),
    "pages-with-missing-alt": (3, "Images without alt text", "Add short, descriptive alt text to content images."),
    "pages-without-lang": (2, "Missing lang attribute", "Set <html lang=\"en\"> (or your language) in the theme."),
    "html-structure": (3, "HTML structure issues (duplicate ids, broken ARIA)", "Make ids unique per page; fix aria references to missing ids."),
    "pages-with-large-svgs": (3, "Large inline SVGs on every page", "Move big SVGs (logos, maps, icons) into cached files instead of repeating them in every page's HTML."),
    "pages-with-duplicated-svgs": (3, "The same SVG repeated many times", "Use one SVG sprite or a cached file."),
    "pages-with-deep-dom": (3, "Very deep HTML (DOM depth)", "Simplify nested wrappers from page builders; it slows rendering on phones."),
    "seo-title-length": (3, "Titles shorter or longer than recommended", "Google cuts titles at roughly 50-60 characters. Shorten the important pages first; don't bulk-edit pages that already get clicks."),
    "seo-meta-description-length": (3, "Meta descriptions too short or too long", "Aim for 120-160 characters that make people want to click."),
    "title-uniqueness": (2, "Duplicate titles", "Every indexable page needs its own title."),
    "description-uniqueness": (2, "Duplicate meta descriptions", "Write a unique description per important page."),
    "slowUrls": (2, "Slow pages", "Pages taking over 3 s to return HTML. Check caching and heavy plugins."),
}
IGNORE = {
    "skipped": "Skipped URLs are mostly external links and things the crawler is told to skip. Normal.",
    "external-urls": "External links found. Normal.",
    "brotli-support": "Not measured: this crawl reads HTML only, so compression/image-format results don't apply. Check them with PageSpeed.",
    "webp-support": "Not measured: images are not downloaded in this crawl.",
    "avif-support": "Not measured: images are not downloaded in this crawl.",
    "security": "Mostly a missing Content-Security-Policy header. Nice to have, not an incident; a strict CSP easily breaks analytics and embeds.",
}
TLS_BAD = re.compile(r"TLSv1\.[01]|SSLv3", re.I)


def label_of(score):
    return "Excellent" if score >= 9 else "Good" if score >= 7 else "Fair" if score >= 5 else "Poor"


def heading_skips(headings):
    """True if the heading outline jumps a level (H1 -> H3, or H3 before any H1/H2)."""
    prev = 0
    for lv in (int(x) for x in re.findall(r"<h([1-6])>", headings or "")):
        if lv > prev + 1:
            return True
        prev = lv
    return False


def adjust_scores(qs, no_h1_index, no_h1_noindex):
    """The crawler's own scores, minus deductions that are not real for this crawl:
    findings that only hit noindex pages, and checks this HTML-only crawl can't measure.
    Returns (overall, label, categories, raw_overall)."""
    cats = []
    for cat in qs.get("categories", []):
        score = float(cat.get("score") or 0)
        deds = []
        for d in cat.get("deductions", []):
            reason, pts = d.get("reason", ""), float(d.get("points") or 0)
            note, refund = "", False
            if re.search(r"without <h1>", reason) and no_h1_noindex and not no_h1_index:
                refund, note = True, f"all {len(no_h1_noindex)} are noindex pages (Google doesn't index them), not counted"
            elif re.search(r"brotli|webp|avif", reason, re.I):
                refund, note = True, "not measured: this crawl reads HTML only, not counted"
            elif re.search(r"critical security", reason, re.I):
                note = "mostly a missing Content-Security-Policy header: nice to have, not an incident"
            if refund:
                score += pts
            deds.append({"points": pts, "reason": reason, "note": note, "counted": not refund})
        score = round(min(10.0, score), 1)
        cats.append({"name": cat.get("name"), "score": score, "label": label_of(score),
                     "weight": cat.get("weight"), "crawler_score": cat.get("score"), "deductions": deds})
    raw = qs.get("overall", {}).get("score")
    if cats and all(c.get("weight") is not None for c in cats):
        overall = round(sum(c["score"] * float(c["weight"]) for c in cats), 1)
    else:
        overall = raw
    return overall, label_of(overall or 0), cats, raw


def load(p):
    with open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def path_of(u):
    p = urlparse((u or "").strip())
    path = p.path or "/"
    last = path.rsplit("/", 1)[-1]
    if not path.endswith("/") and "." not in last:
        path += "/"
    return path


def analyze(folder, domain=""):
    crawl = load(os.path.join(folder, "crawl.json"))
    st = crawl.get("stats", {})
    tables = crawl.get("tables", {})
    results = crawl.get("results", [])
    qs = crawl.get("qualityScores", {})
    out = {"domain": domain, "crawler": crawl.get("crawler", {}).get("version"),
           "pages": st.get("totalUrls", 0),
           "minutes": round((st.get("totalExecutionTime") or 0) / 60, 1),
           "status": st.get("countByStatus", {}),
           "p90_ms": round((st.get("totalRequestsTimesP90") or 0) * 1000),
           "avg_ms": round((st.get("totalRequestsTimesAvg") or 0) * 1000),
           "scores": {},
           "fix": [], "ignore": [], "good": []}
    opts = crawl.get("options", {})
    cap = opts.get("maxVisitedUrls") or 0
    out["capped"] = bool(cap and out["pages"] >= int(cap) * 0.98)
    out["cap"] = cap

    status_by_path = {}
    for r in results:
        p_, s_ = path_of(r.get("url")), str(r.get("status"))
        if status_by_path.get(p_) != "200":
            status_by_path[p_] = s_
    html_ok = {path_of(r["url"]) for r in results if str(r.get("status")) == "200" and r.get("type") == 1}

    def examples(rows, key="url", n=5):
        return [path_of(r.get(key, "")) for r in rows[:n]]

    fixes = []
    # Broken links and server errors first (with examples)
    n404 = tables.get("404", {}).get("rows", [])
    if n404:
        fixes.append({"prio": 1, "title": f"{len(n404)} broken internal link(s)", "advice": ADVICE["404"][2],
                      "examples": [f"{path_of(r.get('url'))} (linked from {path_of(r.get('sourceUqId'))})" for r in n404[:5]]})
    bad = [(p, s) for p, s in status_by_path.items() if s.startswith("5") or s.startswith("-")]
    if bad:
        fixes.append({"prio": 1, "title": f"{len(bad)} page(s) with server errors or timeouts",
                      "advice": "These pages failed while we crawled. Check the server error log.", "examples": [f"{s} {p}" for p, s in bad[:5]]})
    red = tables.get("redirects", {}).get("rows", [])

    # Sitemap vs crawl
    sm = []
    smf = os.path.join(folder, "sitemap-urls.txt")
    if os.path.exists(smf):
        sm = [l.strip().lstrip("﻿") for l in open(smf, encoding="utf-8-sig") if l.strip()]
    seo_rows = tables.get("seo", {}).get("rows", [])
    seo_by_path = {path_of("https://x" + (r.get("urlPathAndQuery") or "/")): r for r in seo_rows}
    sitemap = {"found": bool(sm), "urls": len(set(path_of(u) for u in sm))}
    if sm:
        smp = {path_of(u) for u in sm}
        orphans = sorted(p for p in smp if p not in status_by_path)
        not200 = sorted((p, status_by_path[p]) for p in smp if p in status_by_path and status_by_path[p] != "200")
        noindex = sorted(p for p in smp if seo_by_path.get(p, {}).get("robotsIndex") == "0")
        missing = sorted(p for p in html_ok if p not in smp and seo_by_path.get(p, {}).get("robotsIndex") != "0"
                         and not re.search(r"/(page/\d+|category|tag|author)/", p))
        sitemap.update({"orphans": len(orphans), "not200": len(not200), "noindex": len(noindex), "missing": len(missing)})
        if not200:
            fixes.append({"prio": 1, "title": f"{len(not200)} sitemap URL(s) don't return 200",
                          "advice": "Your sitemap tells Google to index pages that redirect or fail. Remove or update them.",
                          "examples": [f"{s} {p}" for p, s in not200[:5]]})
        if noindex:
            fixes.append({"prio": 2, "title": f"{len(noindex)} noindex page(s) listed in the sitemap",
                          "advice": "Mixed signals: either index them or take them out of the sitemap.", "examples": noindex[:5]})
        if orphans and not out["capped"]:
            fixes.append({"prio": 2, "title": f"{len(orphans)} orphan page(s): in the sitemap, but no internal link reaches them",
                          "advice": "Google finds and ranks pages through links. Link to them from a hub, menu or related posts, or remove them if they don't matter. If the menu link is built by JavaScript, add a plain HTML link too.",
                          "examples": orphans[:5]})
        if len(missing) >= 3:
            fixes.append({"prio": 3, "title": f"{len(missing)} indexable page(s) missing from the sitemap",
                          "advice": "Add the pages you want found to the sitemap (or noindex the ones you don't).", "examples": missing[:5]})
    else:
        fixes.append({"prio": 2, "title": "No sitemap found", "advice": "We checked robots.txt, /sitemap.xml, /sitemap_index.xml and /wp-sitemap.xml. Publish a sitemap and list it in robots.txt.", "examples": []})
    out["sitemap"] = sitemap

    # Multiple H1 examples
    multi_h1 = [r.get("urlPathAndQuery") for r in tables.get("seo-headings", {}).get("rows", []) if len(re.findall(r"<h1>", r.get("headings", ""))) > 1]
    dup_title = [(t, n) for t, n in Counter(r.get("title", "").strip() for r in seo_rows if r.get("title", "").strip()).items() if n > 1]
    no_desc = [r.get("urlPathAndQuery") for r in seo_rows if not r.get("description", "").strip() and r.get("robotsIndex") != "0"]
    no_h1 = [r.get("urlPathAndQuery") for r in seo_rows if not r.get("h1", "").strip() and r.get("robotsIndex") != "0"]
    no_h1_ni = [r.get("urlPathAndQuery") for r in seo_rows if not r.get("h1", "").strip() and r.get("robotsIndex") == "0"]
    ov, lab, cats, raw = adjust_scores(qs, no_h1, no_h1_ni)
    out["scores"] = {"overall": ov, "label": lab, "categories": cats, "crawler_overall": raw,
                     "adjusted": raw is not None and ov != raw}

    def tag(path):
        """Path plus whether Google may index it, so nobody chases noindex pages."""
        p = path_of("https://x" + (path or "/"))
        r = seo_by_path.get(p)
        st_ = status_by_path.get(p, "")
        if st_ and st_ != "200":
            return f"{path} ({st_} redirect)" if st_.startswith("3") else f"{path} ({st_})"
        if r is not None and r.get("robotsIndex") == "0":
            return f"{path} (noindex)"
        return f"{path} (indexable)" if r is not None else path
    skip_rows = [r for r in tables.get("seo-headings", {}).get("rows", []) if heading_skips(r.get("headings"))]
    skip_idx = [r.get("urlPathAndQuery") for r in skip_rows
                if seo_by_path.get(path_of("https://x" + (r.get("urlPathAndQuery") or "/")), {}).get("robotsIndex") != "0"]
    if no_h1:
        fixes.append({"prio": 2, "title": f"{len(no_h1)} page(s) without an H1", "advice": "Every page needs one <h1> that says what it's about.", "examples": [tag(p) for p in no_h1[:5]]})
    if no_desc:
        fixes.append({"prio": 3, "title": f"{len(no_desc)} page(s) without a meta description", "advice": ADVICE["seo-meta-description-length"][2], "examples": no_desc[:5]})
    if dup_title:
        fixes.append({"prio": 2, "title": f"{len(dup_title)} title(s) used on more than one page",
                      "advice": "Pagination pages (/page/2/) repeating the blog title are fine. Anything else needs its own title.",
                      "examples": [f"{n}× {t[:80]}" for t, n in sorted(dup_title, key=lambda x: -x[1])[:5]]})

    seen = set()
    for it in crawl.get("summary", {}).get("items", []):
        code, status, text = it.get("aplCode", ""), it.get("status"), it.get("text", "")
        base = re.sub(r"-[a-z0-9.-]+\.[a-z]{2,}$", "", code) if code.startswith("robots-txt") else code
        if status in ("OK",):
            if code in ("404", "ssl-protocols-modern", "ssl-certificate-trusted", "slowUrls") or code.startswith("ssl-certificate-valid"):
                out["good"].append(text)
            continue
        if status not in ("CRITICAL", "WARNING", "NOTICE"):
            continue
        if code.startswith("ssl-protocol") and TLS_BAD.search(text):
            if "tls" not in seen:
                seen.add("tls")
                fixes.append({"prio": 1, "title": "Old TLS versions (1.0/1.1) are still enabled",
                              "advice": "Set the minimum TLS version to 1.2 (Cloudflare: SSL/TLS → Edge Certificates → Minimum TLS Version). Takes 2 minutes, nothing breaks for real visitors.",
                              "examples": []})
            continue
        if code in IGNORE:
            out["ignore"].append({"title": text, "why": IGNORE[code], "examples": []})
            continue
        if code == "404" or code in seen:
            continue
        seen.add(code)
        if code == "redirects" and red:
            fixes.append({"prio": 3, "title": f"{len(red)} internal link(s) go through a redirect", "advice": ADVICE["redirects"][2],
                          "examples": [f"{path_of(r.get('url'))} → {r.get('targetUrl')} (on {path_of(r.get('sourceUqId'))})" for r in red[:5]]})
            continue
        if code == "pages-with-multiple-h1":
            fixes.append({"prio": 2, "title": text, "advice": ADVICE[code][2], "examples": [tag(p) for p in multi_h1[:5]]})
            continue
        if code == "pages-without-h1":
            if not no_h1:
                out["ignore"].append({"title": text, "why": f"All {len(no_h1_ni)} are noindex pages, which Google doesn't index, so a missing H1 there doesn't matter. Our score doesn't count it.",
                                      "examples": [tag(p) for p in no_h1_ni[:8]]})
            continue  # indexable ones are already listed above with examples
        if code == "pages-with-skipped-heading-levels":
            fixes.append({"prio": 2, "title": f"{text} ({len(skip_idx)} indexable)", "advice": ADVICE[code][2],
                          "examples": [tag(r.get("urlPathAndQuery")) for r in skip_rows[:5]]})
            continue
        if code in ADVICE:
            if status == "NOTICE" and code not in ("seo-title-length", "seo-meta-description-length"):
                continue
            prio, _, adv = ADVICE[code]
            fixes.append({"prio": prio, "title": text, "advice": adv, "examples": []})
        elif status in ("CRITICAL", "WARNING"):
            fixes.append({"prio": 3 if status == "WARNING" else 2, "title": text, "advice": "", "examples": []})

    # Bigger impact first: priority, then how many pages it touches (number at the start of the title)
    def weight(f):
        m = re.match(r"(\d[\d,]*)", f["title"])
        return (f["prio"], -(int(m.group(1).replace(",", "")) if m else 0))
    out["fix"] = sorted(fixes, key=weight)
    fam = Counter()
    for r in results:
        if r.get("type") == 1:
            p = path_of(r.get("url"))
            parts = p.strip("/").split("/")
            fam["home" if p == "/" else ("/" + parts[0] + "/" if len(parts) > 1 else "top-level pages")] += 1
    out["sections"] = fam.most_common(8)
    slow = tables.get("slowest-urls", {}).get("rows", [])
    out["slowest"] = [{"path": path_of(r.get("url")), "ms": round(float(r.get("requestTime", 0)) * 1000)} for r in slow[:5]]
    return out


if __name__ == "__main__":
    print(json.dumps(analyze(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ""), ensure_ascii=False, indent=1))
