#!/usr/bin/env python3
"""Turn a SiteOne Crawler crawl.json (+ sitemap-urls.txt) into the JSON the web page shows.

Usage: python3 analyze.py <folder> [domain] [lang]   -> prints JSON   (lang: en | ka, default en)
Standard library only. Same logic as summarize.py (Markdown report), shaped for the browser:
scores, totals, a prioritised "fix this" list with plain-language advice, and a "safe to ignore" list.
Every visible string exists in English and Georgian (ka); the crawler's own English texts are
translated by pattern (i18n.py), unknown ones stay in English.
"""
import json, os, re, sys
from collections import Counter
from urllib.parse import unquote, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from i18n import crawler_text, label_of, cat_name  # noqa: E402

# aplCode from SiteOne summary -> (priority 1..3, advice en, advice ka)
ADVICE = {
    "404": (1, "Pages link to URLs that return 404. Fix or remove those links.",
            "გვერდები ისეთ მისამართებზე მიუთითებს, რომლებიც 404-ს აბრუნებს. გაასწორეთ ან წაშალეთ ეს ბმულები."),
    "pages-with-multiple-h1": (2, "Keep one <h1> per page (the main topic); turn the others into <h2>.",
                               "თითო გვერდზე დატოვეთ ერთი <h1> (მთავარი თემა), დანარჩენი <h2>-ად აქციეთ."),
    "redirects": (3, "Point the links straight at the final URL. Each hop wastes crawl budget and a little speed.",
                  "ბმული პირდაპირ საბოლოო მისამართზე მიუთითეთ. ყოველი გადამისამართება Google-ის კრაულის ბიუჯეტს ხარჯავს და გვერდს ცოტათი ანელებს."),
    "pages-with-skipped-heading-levels": (2, "Usually one template element (menu, sidebar, TOC title) uses <h3>/<h4> for styling. Change it to a <p> or <span> with the same CSS and the whole site is fixed.",
                                          "ჩვეულებრივ ეს ერთი შაბლონის ელემენტია (მენიუ, გვერდითი ზოლი, სარჩევის სათაური), რომელიც დიზაინისთვის <h3>/<h4>-ს იყენებს. შეცვალეთ <p>-ით ან <span>-ით იგივე CSS-ით და მთელი საიტი ერთბაშად გასწორდება."),
    "pages-with-non-clickable-phone-numbers": (2, "Wrap phone numbers in <a href=\"tel:+...\">. On mobile that is a direct call button, often your best lead source.",
                                               "ტელეფონის ნომერი ჩასვით <a href=\"tel:+...\">-ში. მობილურზე ეს პირდაპირ დარეკვის ღილაკია, ხშირად კლიენტების საუკეთესო წყარო."),
    "pages-without-form-labels": (3, "Give every input a <label for> or aria-label. Screen readers and Google's form understanding both need it.",
                                  "ყველა ველს მიეცით <label for> ან aria-label. ეს სჭირდება ეკრანის წამკითხველ პროგრამებსაც და Google-საც, რომ ფორმა სწორად გაიგოს."),
    "pages-without-aria-labels": (3, "Add aria-label to icon buttons (search, menu, social icons).",
                                  "იკონიან ღილაკებს (ძებნა, მენიუ, სოციალური ქსელები) დაუმატეთ aria-label."),
    "pages-without-main-landmark": (3, "Wrap the main content in <main>. Small accessibility win.",
                                    "გვერდის მთავარი შიგთავსი ჩასვით <main> ელემენტში. პატარა, მაგრამ სასარგებლო ცვლილებაა ხელმისაწვდომობისთვის."),
    "pages-with-missing-alt": (3, "Add short, descriptive alt text to content images.",
                               "შინაარსობრივ სურათებს დაუმატეთ მოკლე, აღწერითი alt ტექსტი."),
    "pages-without-lang": (2, "Set <html lang=\"en\"> (or your language) in the theme.",
                           "თემაში დააყენეთ <html lang=\"ka\"> (ან საიტის ენა)."),
    "html-structure": (3, "Make ids unique per page; fix aria references to missing ids.",
                       "id-ები გვერდზე უნიკალური უნდა იყოს; გაასწორეთ aria მითითებები, რომლებიც არარსებულ id-ზე მიუთითებს."),
    "pages-with-invalid-html": (3, "Make ids unique per page; fix aria references to missing ids.",
                                "id-ები გვერდზე უნიკალური უნდა იყოს; გაასწორეთ aria მითითებები, რომლებიც არარსებულ id-ზე მიუთითებს."),
    "pages-with-large-svgs": (3, "Move big SVGs (logos, maps, icons) into cached files instead of repeating them in every page's HTML.",
                              "დიდი SVG-ები (ლოგო, რუკა, იკონები) ცალკე, ქეშირებად ფაილში გაიტანეთ, რომ ყველა გვერდის HTML-ში არ მეორდებოდეს."),
    "pages-with-duplicated-svgs": (3, "Use one SVG sprite or a cached file.",
                                   "გამოიყენეთ ერთი SVG სპრაიტი ან ქეშირებადი ფაილი."),
    "pages-with-deep-dom": (3, "Simplify nested wrappers from page builders; it slows rendering on phones.",
                            "გაამარტივეთ გვერდის ბილდერის ჩადგმული ბლოკები; ეს ტელეფონზე გვერდის გამოჩენას ანელებს."),
    "seo-title-length": (3, "Google cuts titles at roughly 50-60 characters. Shorten the important pages first; don't bulk-edit pages that already get clicks.",
                         "Google სათაურს დაახლოებით 50-60 სიმბოლოზე ჭრის. ჯერ მნიშვნელოვანი გვერდები შეამოკლეთ; ის გვერდები, რომლებიც უკვე იღებს კლიკებს, მასობრივად ნუ შეცვლით."),
    "seo-meta-description-length": (3, "Aim for 120-160 characters that make people want to click.",
                                    "ეცადეთ 120-160 სიმბოლოს, რომელიც ადამიანს დაკლიკების სურვილს გაუჩენს."),
    "seo-meta-description-missing": (3, "Aim for 120-160 characters that make people want to click.",
                                     "ეცადეთ 120-160 სიმბოლოს, რომელიც ადამიანს დაკლიკების სურვილს გაუჩენს."),
    "title-uniqueness": (2, "Every indexable page needs its own title.", "ყველა ინდექსირებად გვერდს საკუთარი სათაური სჭირდება."),
    "description-uniqueness": (2, "Write a unique description per important page.", "ყოველ მნიშვნელოვან გვერდს უნიკალური აღწერა დაუწერეთ."),
    "slowUrls": (2, "Pages taking over 3 s to return HTML. Check caching and heavy plugins.",
                 "გვერდები, რომლებიც HTML-ს 3 წამზე მეტ ხანს აბრუნებს. შეამოწმეთ ქეშირება და მძიმე პლაგინები."),
}
IGNORE = {
    "skipped": ("Skipped URLs are mostly external links and things the crawler is told to skip. Normal.",
                "გამოტოვებული URL-ები ძირითადად გარე ბმულებია და ის, რისი გამოტოვებაც კრაულერს ჩვენ ვთხოვეთ. ნორმალურია."),
    "external-urls": ("External links found. Normal.", "ნაპოვნია გარე ბმულები. ნორმალურია."),
    "brotli-support": ("Not measured: this crawl reads HTML only, so compression/image-format results don't apply. Check them with PageSpeed.",
                       "არ გაზომილა: ეს კრაული მხოლოდ HTML-ს კითხულობს, ამიტომ შეკუმშვისა და სურათის ფორმატის შედეგები აქ არ ითვლება. შეამოწმეთ PageSpeed-ით."),
    "webp-support": ("Not measured: images are not downloaded in this crawl.", "არ გაზომილა: ამ კრაულში სურათები არ იტვირთება."),
    "avif-support": ("Not measured: images are not downloaded in this crawl.", "არ გაზომილა: ამ კრაულში სურათები არ იტვირთება."),
    "security": ("Mostly a missing Content-Security-Policy header. Nice to have, not an incident; a strict CSP easily breaks analytics and embeds.",
                 "ძირითადად აკლია Content-Security-Policy ჰედერი. სასურველია, მაგრამ ინციდენტი არ არის; მკაცრი CSP ადვილად აფუჭებს ანალიტიკას და ჩაშენებულ ელემენტებს."),
}
TLS_BAD = re.compile(r"TLSv1\.[01]|SSLv3", re.I)


def heading_skips(headings):
    """True if the heading outline jumps a level (H1 -> H3, or H3 before any H1/H2)."""
    prev = 0
    for lv in (int(x) for x in re.findall(r"<h([1-6])>", headings or "")):
        if lv > prev + 1:
            return True
        prev = lv
    return False


def adjust_scores(qs, no_h1_index, no_h1_noindex, lang="en"):
    """The crawler's own scores, minus deductions that are not real for this crawl:
    findings that only hit noindex pages, and checks this HTML-only crawl can't measure.
    Returns (overall, label, categories, raw_overall)."""
    L = (lambda en, ka: ka) if lang == "ka" else (lambda en, ka: en)
    cats = []
    for cat in qs.get("categories", []):
        score = float(cat.get("score") or 0)
        deds = []
        for d in cat.get("deductions", []):
            reason, pts = d.get("reason", ""), float(d.get("points") or 0)
            note, refund = "", False
            if re.search(r"without <h1>", reason) and no_h1_noindex and not no_h1_index:
                refund = True
                note = L(f"all {len(no_h1_noindex)} are noindex pages (Google doesn't index them), not counted",
                         f"ყველა {len(no_h1_noindex)} noindex გვერდია (Google მათ არ აინდექსირებს), არ ითვლება")
            elif re.search(r"brotli|webp|avif", reason, re.I):
                refund, note = True, L("not measured: this crawl reads HTML only, not counted",
                                       "არ გაზომილა: ეს კრაული მხოლოდ HTML-ს კითხულობს, არ ითვლება")
            elif re.search(r"critical security", reason, re.I):
                note = L("mostly a missing Content-Security-Policy header: nice to have, not an incident",
                         "ძირითადად აკლია Content-Security-Policy ჰედერი: სასურველია, მაგრამ ინციდენტი არ არის")
            if refund:
                score += pts
            deds.append({"points": pts, "reason": crawler_text(reason, lang), "note": note, "counted": not refund})
        score = round(min(10.0, score), 1)
        cats.append({"name": cat_name(cat.get("name"), lang), "score": score, "label": label_of(score, lang),
                     "weight": cat.get("weight"), "crawler_score": cat.get("score"), "deductions": deds})
    raw = qs.get("overall", {}).get("score")
    if cats and all(c.get("weight") is not None for c in cats):
        overall = round(sum(c["score"] * float(c["weight"]) for c in cats), 1)
    else:
        overall = raw
    return overall, label_of(overall or 0, lang), cats, raw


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


def analyze(folder, domain="", lang="en"):
    lang = "ka" if lang == "ka" else "en"
    L = (lambda en, ka: ka) if lang == "ka" else (lambda en, ka: en)
    T = lambda s: crawler_text(s, lang)  # noqa: E731
    adv = lambda code: ADVICE[code][2 if lang == "ka" else 1]  # noqa: E731
    crawl = load(os.path.join(folder, "crawl.json"))
    st = crawl.get("stats", {})
    tables = crawl.get("tables", {})
    results = crawl.get("results", [])
    qs = crawl.get("qualityScores", {})
    out = {"domain": domain, "lang": lang, "crawler": crawl.get("crawler", {}).get("version"),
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

    fixes = []
    # Broken links and server errors first (with examples)
    n404 = tables.get("404", {}).get("rows", [])
    if n404:
        fixes.append({"prio": 1, "title": L(f"{len(n404)} broken internal link(s)", f"{len(n404)} გატეხილი შიდა ბმული"), "advice": adv("404"),
                      "examples": [L(f"{path_of(r.get('url'))} (linked from {path_of(r.get('sourceUqId'))})",
                                     f"{path_of(r.get('url'))} (ბმული გვერდიდან {path_of(r.get('sourceUqId'))})") for r in n404[:5]]})
    bad = [(p, s) for p, s in status_by_path.items() if s.startswith("5") or s.startswith("-")]
    if bad:
        fixes.append({"prio": 1, "title": L(f"{len(bad)} page(s) with server errors or timeouts", f"{len(bad)} გვერდზე სერვერის შეცდომა ან დროის ამოწურვა"),
                      "advice": L("These pages failed while we crawled. Check the server error log.",
                                  "ეს გვერდები კრაულის დროს ვერ ჩაიტვირთა. შეამოწმეთ სერვერის შეცდომების ლოგი."),
                      "examples": [f"{s} {p}" for p, s in bad[:5]]})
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
            fixes.append({"prio": 1, "title": L(f"{len(not200)} sitemap URL(s) don't return 200", f"საიტმეპის {len(not200)} მისამართი 200-ს არ აბრუნებს"),
                          "advice": L("Your sitemap tells Google to index pages that redirect or fail. Remove or update them.",
                                      "საიტმეპი Google-ს სთხოვს, დააინდექსიროს გვერდები, რომლებიც გადამისამართდება ან არ იხსნება. წაშალეთ ან განაახლეთ ისინი."),
                          "examples": [f"{s} {p}" for p, s in not200[:5]]})
        if noindex:
            fixes.append({"prio": 2, "title": L(f"{len(noindex)} noindex page(s) listed in the sitemap", f"საიტმეპში {len(noindex)} noindex გვერდია"),
                          "advice": L("Mixed signals: either index them or take them out of the sitemap.",
                                      "ურთიერთსაწინააღმდეგო სიგნალია: ან გახსენით ინდექსაციისთვის, ან ამოიღეთ საიტმეპიდან."),
                          "examples": noindex[:5]})
        if orphans and not out["capped"]:
            fixes.append({"prio": 2, "title": L(f"{len(orphans)} orphan page(s): in the sitemap, but no internal link reaches them",
                                                f"{len(orphans)} ობოლი გვერდი: საიტმეპშია, მაგრამ მასზე არც ერთი შიდა ბმული არ მიდის"),
                          "advice": L("Google finds and ranks pages through links. Link to them from a hub, menu or related posts, or remove them if they don't matter. If the menu link is built by JavaScript, add a plain HTML link too.",
                                      "Google გვერდებს ბმულებით პოულობს და აფასებს. დაუკავშირეთ ისინი ჰაბიდან, მენიუდან ან მსგავსი სტატიებიდან, ან წაშალეთ, თუ არ გჭირდებათ. თუ მენიუს ბმულს JavaScript აწყობს, ჩვეულებრივი HTML ბმულიც დაამატეთ."),
                          "examples": orphans[:5]})
        if len(missing) >= 3:
            fixes.append({"prio": 3, "title": L(f"{len(missing)} indexable page(s) missing from the sitemap", f"{len(missing)} ინდექსირებადი გვერდი საიტმეპში არ არის"),
                          "advice": L("Add the pages you want found to the sitemap (or noindex the ones you don't).",
                                      "საიტმეპში დაამატეთ გვერდები, რომლებიც გინდათ რომ Google-მა იპოვოს (ან დანარჩენებს noindex მიეცით)."),
                          "examples": missing[:5]})
    else:
        fixes.append({"prio": 2, "title": L("No sitemap found", "საიტმეპი ვერ ვიპოვეთ"),
                      "advice": L("We checked robots.txt, /sitemap.xml, /sitemap_index.xml and /wp-sitemap.xml. Publish a sitemap and list it in robots.txt.",
                                  "შევამოწმეთ robots.txt, /sitemap.xml, /sitemap_index.xml და /wp-sitemap.xml. გამოაქვეყნეთ საიტმეპი და მიუთითეთ robots.txt-ში."),
                      "examples": []})
    out["sitemap"] = sitemap

    # Multiple H1 examples
    multi_h1 = [r.get("urlPathAndQuery") for r in tables.get("seo-headings", {}).get("rows", []) if len(re.findall(r"<h1>", r.get("headings", ""))) > 1]
    dup_title = [(t, n) for t, n in Counter(r.get("title", "").strip() for r in seo_rows if r.get("title", "").strip()).items() if n > 1]
    no_desc = [r.get("urlPathAndQuery") for r in seo_rows if not r.get("description", "").strip() and r.get("robotsIndex") != "0"]
    no_h1 = [r.get("urlPathAndQuery") for r in seo_rows if not r.get("h1", "").strip() and r.get("robotsIndex") != "0"]
    no_h1_ni = [r.get("urlPathAndQuery") for r in seo_rows if not r.get("h1", "").strip() and r.get("robotsIndex") == "0"]
    ov, lab, cats, raw = adjust_scores(qs, no_h1, no_h1_ni, lang)
    out["scores"] = {"overall": ov, "label": lab, "categories": cats, "crawler_overall": raw,
                     "adjusted": raw is not None and ov != raw}

    def tag(path):
        """Path plus whether Google may index it, so nobody chases noindex pages."""
        p = path_of("https://x" + (path or "/"))
        r = seo_by_path.get(p)
        st_ = status_by_path.get(p, "")
        if st_ and st_ != "200":
            return f"{path} ({st_} {L('redirect', 'გადამისამართება')})" if st_.startswith("3") else f"{path} ({st_})"
        if r is not None and r.get("robotsIndex") == "0":
            return f"{path} (noindex)"
        return f"{path} ({L('indexable', 'ინდექსირებადი')})" if r is not None else path
    skip_rows = [r for r in tables.get("seo-headings", {}).get("rows", []) if heading_skips(r.get("headings"))]
    skip_idx = [r.get("urlPathAndQuery") for r in skip_rows
                if seo_by_path.get(path_of("https://x" + (r.get("urlPathAndQuery") or "/")), {}).get("robotsIndex") != "0"]
    if no_h1:
        fixes.append({"prio": 2, "title": L(f"{len(no_h1)} page(s) without an H1", f"{len(no_h1)} გვერდს H1 სათაური არ აქვს"),
                      "advice": L("Every page needs one <h1> that says what it's about.", "ყველა გვერდს სჭირდება ერთი <h1>, რომელიც ამბობს, რას ეხება გვერდი."),
                      "examples": [tag(p) for p in no_h1[:5]]})
    if no_desc:
        fixes.append({"prio": 3, "title": L(f"{len(no_desc)} page(s) without a meta description", f"{len(no_desc)} გვერდს მეტა აღწერა (meta description) არ აქვს"),
                      "advice": adv("seo-meta-description-length"), "examples": no_desc[:5]})
    if dup_title:
        fixes.append({"prio": 2, "title": L(f"{len(dup_title)} title(s) used on more than one page", f"{len(dup_title)} სათაური (title) ერთზე მეტ გვერდზე მეორდება"),
                      "advice": L("Pagination pages (/page/2/) repeating the blog title are fine. Anything else needs its own title.",
                                  "პაგინაციის გვერდებზე (/page/2/) ბლოგის სათაურის გამეორება ნორმალურია. ყველა სხვა გვერდს საკუთარი სათაური სჭირდება."),
                      "examples": [f"{n}× {t[:80]}" for t, n in sorted(dup_title, key=lambda x: -x[1])[:5]]})

    seen = set()
    for it in crawl.get("summary", {}).get("items", []):
        code, status, text = it.get("aplCode", ""), it.get("status"), it.get("text", "")
        if status in ("OK",):
            if code in ("404", "ssl-protocols-modern", "ssl-certificate-trusted", "slowUrls") or code.startswith("ssl-certificate-valid"):
                out["good"].append(T(text))
            continue
        if status not in ("CRITICAL", "WARNING", "NOTICE"):
            continue
        if code.startswith("ssl-protocol") and TLS_BAD.search(text):
            if "tls" not in seen:
                seen.add("tls")
                fixes.append({"prio": 1, "title": L("Old TLS versions (1.0/1.1) are still enabled", "ძველი TLS ვერსიები (1.0/1.1) ჯერ კიდევ ჩართულია"),
                              "advice": L("Set the minimum TLS version to 1.2 (Cloudflare: SSL/TLS → Edge Certificates → Minimum TLS Version). Takes 2 minutes, nothing breaks for real visitors.",
                                          "მინიმალური TLS ვერსია დააყენეთ 1.2-ზე (Cloudflare: SSL/TLS → Edge Certificates → Minimum TLS Version). 2 წუთის საქმეა და რეალურ ვიზიტორებს არაფერი უფუჭდებათ."),
                              "examples": []})
            continue
        if code in IGNORE:
            out["ignore"].append({"title": T(text), "why": IGNORE[code][1 if lang == "ka" else 0], "examples": []})
            continue
        if code == "404" or code in seen:
            continue
        seen.add(code)
        if code == "redirects" and red:
            fixes.append({"prio": 3, "title": L(f"{len(red)} internal link(s) go through a redirect", f"{len(red)} შიდა ბმული გადამისამართებაზე გადის"),
                          "advice": adv("redirects"),
                          "examples": [L(f"{path_of(r.get('url'))} → {r.get('targetUrl')} (on {path_of(r.get('sourceUqId'))})",
                                         f"{path_of(r.get('url'))} → {r.get('targetUrl')} (გვერდზე {path_of(r.get('sourceUqId'))})") for r in red[:5]]})
            continue
        if code == "pages-with-multiple-h1":
            fixes.append({"prio": 2, "title": T(text), "advice": adv(code), "examples": [tag(p) for p in multi_h1[:5]]})
            continue
        if code == "pages-without-h1":
            if not no_h1:
                out["ignore"].append({"title": T(text), "why": L(f"All {len(no_h1_ni)} are noindex pages, which Google doesn't index, so a missing H1 there doesn't matter. Our score doesn't count it.",
                                                               f"ყველა {len(no_h1_ni)} noindex გვერდია, რომლებსაც Google არ აინდექსირებს, ამიტომ იქ H1-ის არქონას მნიშვნელობა არ აქვს. ჩვენს ქულაში არ ითვლება."),
                                      "examples": [tag(p) for p in no_h1_ni[:8]]})
            continue  # indexable ones are already listed above with examples
        if code == "pages-with-skipped-heading-levels":
            fixes.append({"prio": 2, "title": f"{T(text)} ({len(skip_idx)} {L('indexable', 'ინდექსირებადი')})", "advice": adv(code),
                          "examples": [tag(r.get("urlPathAndQuery")) for r in skip_rows[:5]]})
            continue
        if code in ADVICE:
            if status == "NOTICE" and code not in ("seo-title-length", "seo-meta-description-length"):
                continue
            fixes.append({"prio": ADVICE[code][0], "title": T(text), "advice": adv(code), "examples": []})
        elif status in ("CRITICAL", "WARNING"):
            fixes.append({"prio": 3 if status == "WARNING" else 2, "title": T(text), "advice": "", "examples": []})

    # Bigger impact first: priority, then how many pages it touches (first number in the title)
    def weight(f):
        m = re.search(r"(\d[\d,]*)", f["title"])
        return (f["prio"], -(int(m.group(1).replace(",", "")) if m else 0))
    out["fix"] = sorted(fixes, key=weight)
    fam = Counter()
    for r in results:
        if r.get("type") == 1:
            p = path_of(r.get("url"))
            parts = p.strip("/").split("/")
            fam[L("home", "მთავარი") if p == "/" else ("/" + parts[0] + "/" if len(parts) > 1 else L("top-level pages", "პირველი დონის გვერდები"))] += 1
    out["sections"] = fam.most_common(8)
    slow = tables.get("slowest-urls", {}).get("rows", [])
    out["slowest"] = [{"path": shown(path_of(r.get("url"))), "ms": round(float(r.get("requestTime", 0)) * 1000)} for r in slow[:5]]
    for lst in (out["fix"], out["ignore"]):
        for f in lst:
            f["examples"] = [shown(x) for x in f.get("examples") or []]
    return out


def shown(s):
    """Percent-encoded paths (e.g. Georgian slugs) as people read them."""
    return unquote(s) if re.search(r"%[0-9A-Fa-f]{2}", s or "") else s


if __name__ == "__main__":
    a = sys.argv[1:] + ["", ""]
    print(json.dumps(analyze(a[0], a[1], a[2] or "en"), ensure_ascii=False, indent=1))
