"""Georgian (ka) translations for the crawler's own English texts, score labels and API messages.

The crawler (SiteOne) writes its findings in English. We translate the ones we know by pattern;
anything new stays in English rather than being guessed. Standard library only.
"""
import re
from datetime import datetime

LABELS = {"Excellent": "შესანიშნავი", "Good": "კარგი", "Fair": "საშუალო", "Poor": "სუსტი"}
CATS = {"Performance": "სისწრაფე", "SEO": "SEO", "Security": "უსაფრთხოება",
        "Accessibility": "ხელმისაწვდომობა", "Best Practices": "საუკეთესო პრაქტიკა"}


def label_of(score, lang="en"):
    en = "Excellent" if score >= 9 else "Good" if score >= 7 else "Fair" if score >= 5 else "Poor"
    return LABELS[en] if lang == "ka" else en


def cat_name(name, lang="en"):
    return CATS.get(name, name) if lang == "ka" else name


# (regex on the English text, Georgian template using the regex groups)
_N = r"([\d,]+)"
PATTERNS = [
    # summary items (findings)
    (rf"^{_N} page\(s\) with multiple <h1> headings?$", "{0} გვერდზე ერთზე მეტი <h1> სათაურია"),
    (rf"^{_N} page\(s\) with multiple <h1>$", "{0} გვერდზე ერთზე მეტი <h1> სათაურია"),
    (rf"^Redirects - {_N} redirects? found$", "{0} გადამისამართება"),
    (rf"^{_N} redirect\(s\) found$", "{0} გადამისამართება"),
    (rf"^{_N} page\(s\) do not support Brotli compression\.?$", "{0} გვერდი Brotli შეკუმშვას არ იყენებს."),
    (r"^No WebP image found on the website\.?$", "საიტზე WebP ფორმატის სურათი ვერ ვიპოვეთ."),
    (r"^No AVIF image found on the website\.?$", "საიტზე AVIF ფორმატის სურათი ვერ ვიპოვეთ."),
    (r"^No Brotli compression support$", "Brotli შეკუმშვა არ არის"),
    (r"^No WebP image support$", "WebP სურათები არ არის"),
    (r"^No AVIF image support$", "AVIF სურათები არ არის"),
    (rf"^{_N} page\(s\) with skipped heading levels$", "{0} გვერდზე სათაურების დონე გამოტოვებულია"),
    (rf"^{_N} page\(s\) with non-clickable \(non-interactive\) phone numbers$", "{0} გვერდზე ტელეფონის ნომერი დასაჭერი ბმული არ არის"),
    (rf"^{_N} page\(s\) with non-clickable phone numbers$", "{0} გვერდზე ტელეფონის ნომერი დასაჭერი ბმული არ არის"),
    (rf"^{_N} page\(s\) without form labels$", "{0} გვერდზე ფორმის ველს წარწერა (label) არ აქვს"),
    (rf"^{_N} page\(s\) with unnamed links/buttons \(icon-only without aria-label\)$", "{0} გვერდზე არის უსახელო ბმული ან ღილაკი (მხოლოდ იკონი, aria-label-ის გარეშე)"),
    (rf"^{_N} page\(s\) without aria labels$", "{0} გვერდზე ბმულს ან ღილაკს სახელი (aria-label) არ აქვს"),
    (rf"^{_N} page\(s\) without a main landmark$", "{0} გვერდს <main> ელემენტი არ აქვს"),
    (rf"^{_N} page\(s\) with a title outside the recommended (\d+-\d+) characters$", "{0} გვერდის სათაური (title) რეკომენდებულ {1} სიმბოლოში არ ჯდება"),
    (rf"^{_N} page\(s\) with a meta description outside the recommended (\d+-\d+) characters$", "{0} გვერდის მეტა აღწერა რეკომენდებულ {1} სიმბოლოში არ ჯდება"),
    (rf"^{_N} page\(s\) without a meta description$", "{0} გვერდს მეტა აღწერა არ აქვს"),
    (rf"^{_N} page\(s\) without a <title>$", "{0} გვერდს <title> არ აქვს"),
    (rf"^{_N} page\(s\) without a canonical URL$", "{0} გვერდს canonical მისამართი არ აქვს"),
    (rf"^Security - {_N} pages?\(s\) with critical finding\(s\)\.?$", "უსაფრთხოება: {0} გვერდზე კრიტიკული შენიშვნაა (ძირითადად აკლია უსაფრთხოების ჰედერები)."),
    (rf"^Security - {_N} pages?\(s\) with warning\(s\)\.?$", "უსაფრთხოება: {0} გვერდზე გაფრთხილებაა."),
    (rf"^Security - {_N} pages?\(s\) with notice\(s\)\.?$", "უსაფრთხოება: {0} გვერდზე შენიშვნაა."),
    (rf"^{_N} page\(s\) with critical security findings$", "{0} გვერდზე უსაფრთხოების კრიტიკული შენიშვნაა"),
    (r"^Insecure TLS protocol versions supported$", "ჩართულია ძველი, დაუცველი TLS ვერსიები"),
    (r"^SSL/TLS protocol (\S+) is unsafe\.?$", "SSL/TLS პროტოკოლი {0} დაუცველია."),
    (rf"^Skipped URLs - {_N} skipped URLs found$", "{0} გამოტოვებული URL"),
    (rf"^External URLs - {_N} external URL\(s\) found$", "{0} გარე ბმული"),
    (rf"^{_N} page\(s\) with large inline SVGs.*$", "{0} გვერდზე დიდი ჩაშენებული SVG-ებია (5 KB-ზე მეტი)"),
    (rf"^{_N} page\(s\) with duplicated inline SVGs.*$", "{0} გვერდზე ერთი და იგივე SVG ბევრჯერ მეორდება"),
    (rf"^{_N} page\(s\) with HTML structural issues.*$", "{0} გვერდზე HTML სტრუქტურის შეცდომაა (განმეორებული id ან გაწყვეტილი ARIA მითითება)"),
    (rf"^{_N} page\(s\) without <h1> heading$", "{0} გვერდს <h1> სათაური არ აქვს"),
    (rf"^{_N} page\(s\) without <h1>$", "{0} გვერდს <h1> სათაური არ აქვს"),
    (rf"^{_N} page\(s\) without lang attribute$", "{0} გვერდს lang ატრიბუტი არ აქვს"),
    (rf"^{_N} page\(s\) without image alt attributes$", "{0} გვერდზე სურათს alt ტექსტი არ აქვს"),
    (rf"^{_N} page\(s\) with DOM depth.*$", "{0} გვერდზე HTML ძალიან ღრმადაა ჩადგმული"),
    (rf"^{_N} page\(s\) exceed(?:ed|s)? the page-weight budget.*$", "{0} გვერდი ზედმეტად მძიმეა"),
    (rf"^{_N} slow URL\(s\).*$", "{0} ნელი გვერდი"),
    # "already good" items
    (r"^404 OK - all pages exists?, no non-existent pages found$", "გატეხილი ბმული (404) არ არის: ყველა გვერდი არსებობს."),
    (r"^SSL/TLS certificate chain is trusted by the system CA store\.?$", "SSL/TLS სერტიფიკატი სანდოა."),
    (r"^Only modern TLS protocols are supported \(no SSLv3 / TLS 1\.0 / TLS 1\.1\)\.?$", "მხოლოდ თანამედროვე TLS ვერსიებია ჩართული (SSLv3 / TLS 1.0 / TLS 1.1 გამორთულია)."),
    (r"^SSL/TLS certificate is valid until (.+?)\. Issued by (.+?)\. Subject is .*$", "SSL/TLS სერტიფიკატი მოქმედია {0}-მდე. გამცემი: {1}."),
    (r"^Performance OK - all non-media URLs are faster than (\d+) seconds?$", "სისწრაფე წესრიგშია: ყველა გვერდი {0} წამზე სწრაფად პასუხობს."),
]
_COMPILED = [(re.compile(p), t) for p, t in PATTERNS]


def crawler_text(text, lang="en"):
    if lang != "ka" or not text:
        return text
    s = text.strip()
    for rx, tpl in _COMPILED:
        m = rx.match(s)
        if m:
            g = [_date(x) for x in m.groups()]
            return tpl.format(*g)
    return text


def _date(s):
    """'Feb 20 09:04:03 2027 GMT' -> '2027-02-20' (certificate dates); anything else unchanged."""
    try:
        return datetime.strptime(s or "", "%b %d %H:%M:%S %Y %Z").strftime("%Y-%m-%d")
    except ValueError:
        return s


# API / error messages shown on the page (English text -> Georgian)
MESSAGES = {
    "Please enter a domain like example.com": "შეიყვანეთ დომენი, მაგალითად example.com",
    "Please enter a public website.": "შეიყვანეთ საჯარო ვებსაიტი.",
    "This site was already audited several times today. Try again tomorrow.": "ეს საიტი დღეს უკვე რამდენჯერმე შემოწმდა. სცადეთ ხვალ.",
    "You can run one full-site audit per day. Come back tomorrow, or contact us and we'll run it for you.":
        "დღეში ერთი მთელი საიტის აუდიტის გაშვება შეგიძლიათ. დაბრუნდით ხვალ, ან მოგვწერეთ და ჩვენ გავუშვებთ.",
    "We've hit today's audit limit. Please try again tomorrow.": "დღევანდელი აუდიტების ლიმიტი ამოიწურა. სცადეთ ხვალ.",
    "We couldn't find that domain in DNS.": "ეს დომენი DNS-ში ვერ ვიპოვეთ.",
    "That domain points to a private address.": "ეს დომენი კერძო (შიდა) მისამართზე მიუთითებს.",
    "The site's firewall (Cloudflare) blocked our crawler with a challenge, so we couldn't read the pages.":
        "საიტის ფაიერვოლმა (Cloudflare) ჩვენი კრაულერი შემოწმების გვერდით დაბლოკა, ამიტომ გვერდებს ვერ წავიკითხეთ.",
    "The crawl did not finish (timeout or the site stopped answering).": "კრაული ვერ დასრულდა (დრო ამოიწურა ან საიტმა პასუხი შეწყვიტა).",
    "Please enter a valid email and tick the box.": "შეიყვანეთ სწორი ელფოსტა და მონიშნეთ თანხმობის ველი.",
    "Not found": "ვერ მოიძებნა",
    "Unexpected error": "მოულოდნელი შეცდომა",
}
_REDIRECT = re.compile(r"^(\S+) redirects to another domain \((\S+)\)\. Run the audit on (\S+) instead\.$")


def message(text, lang="en"):
    if lang != "ka" or not text:
        return text
    if text in MESSAGES:
        return MESSAGES[text]
    m = _REDIRECT.match(text)
    if m:
        return f"{m.group(1)} სხვა დომენზე ({m.group(2)}) გადამისამართდება. გაუშვით აუდიტი {m.group(3)}-ზე."
    return text
