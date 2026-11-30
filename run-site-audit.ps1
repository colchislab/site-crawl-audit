<#
  Site Crawl Audit by Colchis Lab (read-only, runs on your PC). MIT licence.
  https://colchislab.com/audit/  |  https://github.com/colchislab/site-crawl-audit
  Uses: SiteOne Crawler (MIT, github.com/janreges/siteone-crawler) for the crawl,
        Google PageSpeed Insights API (Lighthouse on Google's servers) for speed.
  Nothing is installed on the web servers. The crawler only reads public pages,
  politely (2 workers, max 4 requests/second, max 4000 URLs, query strings dropped,
  robots.txt respected). It stops before crawling if Cloudflare challenges the preflight.

  Run in PowerShell:
    powershell -ExecutionPolicy Bypass -File .\run-site-audit.ps1 -Site example.com
    powershell -ExecutionPolicy Bypass -File .\run-site-audit.ps1 -Site example.com -Pages "/","/pricing/"
  Optional: $env:PSI_KEY = "<Google API key>" for more PageSpeed quota.

  Output: .\out\<site>-<date>\  (crawl.json, crawl.html, sitemap-urls.txt, psi-*.json)
  Then: python summarize.py .\out\<site>-<date>   ->  AUDIT-REPORT.md
#>
param(
  [Parameter(Mandatory=$true)][string]$Site,
  [string[]]$Pages = @("/"),
  [string]$TimeZone = "UTC",
  [int]$Workers = 2,
  [int]$MaxReqsPerSec = 4,
  [switch]$SkipPsi,
  [switch]$SkipCrawl,
  [int]$MaxUrls = 4000
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Stamp = Get-Date -Format "yyyy-MM-dd"
$Out = Join-Path $Root "out\$Site-$Stamp"
New-Item -ItemType Directory -Force -Path $Out | Out-Null
$Base = "https://$Site"
# One UA for preflight, sitemaps and crawl, so a Cloudflare block shows up in the preflight.
$UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 SiteCrawlAudit/1.0 (+https://github.com/colchislab/site-crawl-audit)"

function Get-Text($resp) {
  $c = $resp.Content
  if ($c -is [byte[]]) { return [Text.Encoding]::UTF8.GetString($c) }
  return [string]$c
}

# Pages for PageSpeed: -Pages "/","/pricing/" (max ~5 without an API key)
$Site = ($Site -replace "^https?://","").TrimEnd("/")

function Write-Step($t) { Write-Host "`n=== $t" -ForegroundColor Cyan }

# ---------- 1. SiteOne Crawler binary ----------
$ToolDir = Join-Path $Root "bin"
$Exe = Get-ChildItem -Path $ToolDir -Recurse -Filter "siteone-crawler.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $SkipCrawl -and -not $Exe) {
  Write-Step "Downloading SiteOne Crawler (latest release from GitHub)"
  New-Item -ItemType Directory -Force -Path $ToolDir | Out-Null
  $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/janreges/siteone-crawler/releases/latest" -Headers @{ "User-Agent" = $UA }
  $asset = $rel.assets | Where-Object { $_.name -match "win" -and $_.name -match "(x64|x86_64|amd64)" -and $_.name -match "\.zip$" } | Select-Object -First 1
  if (-not $asset) { $asset = $rel.assets | Where-Object { $_.name -match "win" -and $_.name -match "\.zip$" } | Select-Object -First 1 }
  if (-not $asset) { throw "No Windows zip found in release $($rel.tag_name). Download it by hand from github.com/janreges/siteone-crawler/releases into $ToolDir" }
  Write-Host "Release $($rel.tag_name): $($asset.name)"
  $zip = Join-Path $ToolDir $asset.name
  Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $zip -UseBasicParsing
  Expand-Archive -Path $zip -DestinationPath $ToolDir -Force
  $Exe = Get-ChildItem -Path $ToolDir -Recurse -Filter "siteone-crawler.exe" | Select-Object -First 1
  if (-not $Exe) { throw "siteone-crawler.exe not found after unzip" }
}

# ---------- 2. Preflight: is Cloudflare letting us through? ----------
Write-Step "Preflight (Cloudflare / origin check)"
$preUrls = @("$Base/")
$preUrls += ($Pages | Select-Object -Skip 1 -First 1 | ForEach-Object { "$Base$_" })
foreach ($pu in $preUrls) {
  try {
    $r = Invoke-WebRequest -Uri $pu -UseBasicParsing -UserAgent $UA -TimeoutSec 30 -MaximumRedirection 5
    $body = Get-Text $r
    $mit = $r.Headers["cf-mitigated"]
    if ($mit -or $body -match "Just a moment|cf-challenge|challenge-platform") {
      throw "Cloudflare challenge on $pu (cf-mitigated=$mit). Stop: allow your IP in Cloudflare WAF first (see README)."
    }
    Write-Host "  OK $($r.StatusCode) $pu  cf-cache-status=$($r.Headers['cf-cache-status'])"
  } catch {
    Write-Host "  ! Preflight failed: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "  Not crawling. Nothing was sent beyond these test requests." -ForegroundColor Red
    exit 2
  }
  Start-Sleep -Seconds 1
}

# ---------- 3. Sitemap URLs ----------
# We read robots.txt AND probe the usual paths, and record which sitemap each URL came from
# (a stray /wp-sitemap.xml or /sitemap_index.xml next to your real sitemap is itself a finding).
Write-Step "Reading sitemaps"
$sitemapRows = New-Object System.Collections.Generic.List[object]
$seenMaps = @{}
function Get-SitemapLocs([string]$url, [int]$depth, [string]$via) {
  $url = $url.Trim()
  if ($depth -gt 2 -or $seenMaps.ContainsKey($url)) { return }
  $seenMaps[$url] = $true
  try {
    $r = Invoke-WebRequest -Uri $url -UseBasicParsing -UserAgent $UA -TimeoutSec 30 -MaximumRedirection 0 -ErrorAction Stop
    $xml = [xml](Get-Text $r)
  } catch {
    if ($via -eq "robots") { Write-Host "  ! robots.txt lists $url but it fails: $($_.Exception.Message)" -ForegroundColor Yellow }
    return
  }
  if ($xml.sitemapindex) {
    Write-Host "  $url (index, via $via)"
    foreach ($sm in $xml.sitemapindex.sitemap) { Get-SitemapLocs ([string]$sm.loc) ($depth + 1) $via }
  } elseif ($xml.urlset) {
    $n = 0
    foreach ($u in $xml.urlset.url) { $script:sitemapRows.Add([pscustomobject]@{ url = ([string]$u.loc).Trim(); sitemap = $url; via = $via }); $n++ }
    Write-Host "  $url -> $n URLs (via $via)"
  }
}
try {
  $robots = Get-Text (Invoke-WebRequest -Uri "$Base/robots.txt" -UseBasicParsing -UserAgent $UA -TimeoutSec 30)
  $robots | Out-File -Encoding utf8 (Join-Path $Out "robots.txt")
  $maps = ($robots -split "`n") | Where-Object { $_ -match "^\s*Sitemap:\s*\S+" } | ForEach-Object { ($_ -replace "^\s*Sitemap:\s*", "").Trim() }
  foreach ($m in ($maps | Select-Object -Unique)) { Get-SitemapLocs $m 0 "robots" }
} catch { Write-Host "  ! robots.txt not readable: $($_.Exception.Message)" -ForegroundColor Yellow }
foreach ($probe in @("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml")) {
  Get-SitemapLocs "$Base$probe" 0 "probe"
}
$sitemapRows | Export-Csv -NoTypeInformation -Encoding UTF8 (Join-Path $Out "sitemap-urls.csv")
$sitemapRows | Select-Object -ExpandProperty url | Sort-Object -Unique | Out-File -Encoding utf8 (Join-Path $Out "sitemap-urls.txt")
Write-Host "Sitemap URLs total (unique): $(($sitemapRows | Select-Object -ExpandProperty url | Sort-Object -Unique).Count)"

# ---------- 4. Crawl ----------
if (-not $SkipCrawl) {
  Write-Step "Crawling $Base (pages only, $Workers workers, max $MaxReqsPerSec req/s). Max $MaxUrls URLs, robots.txt respected. ~10-20 min."
  $crawlArgs = @(
    "--url=$Base/",
    "--workers=$Workers",
    "--max-reqs-per-sec=$MaxReqsPerSec",
    "--timeout=20",
    "--user-agent=$UA!",
    "--max-visited-urls=$MaxUrls",
    "--max-queue-length=$MaxUrls",
    "--remove-query-params",
    "--disable-all-assets",
    "--ignore-regex=/(wp-admin|wp-login|xmlrpc|admin-ajax|\/feed\/|\/embed|\.pdf$|\/wp-json|\/cdn-cgi\/)/i",
    "--extra-columns=Title,Description",
    "--rows-limit=10000",
    "--timezone=$TimeZone",
    "--no-cache",
    "--output-json-file=$Out\crawl.json",
    "--output-html-report=$Out\crawl.html",
    "--output-text-file=$Out\crawl.txt"
  )
  & $Exe.FullName @crawlArgs
  Write-Host "Crawl exit code: $LASTEXITCODE"
  if (-not (Test-Path "$Out\crawl.json")) { Write-Host "  ! crawl.json missing, crawl failed" -ForegroundColor Red }
}

# ---------- 5. PageSpeed Insights (mobile) ----------
if (-not $SkipPsi) {
  Write-Step "PageSpeed Insights (mobile) for key pages"
  $pages = $Pages
  $i = 0
  foreach ($p in $pages) {
    $i++
    $u = "$Base$p"
    $q = "url=" + [uri]::EscapeDataString($u) + "&strategy=mobile&category=performance&category=seo&category=accessibility&category=best-practices"
    if ($env:PSI_KEY) { $q += "&key=$($env:PSI_KEY)" }
    try {
      $psiFile = Join-Path $Out "psi-$i.json"
      # Anonymous PSI quota is tiny (429s). Retry with backoff; a free API key ($env:PSI_KEY) fixes it for good.
      for ($try = 1; $try -le 3; $try++) {
        try { Invoke-WebRequest -Uri "https://www.googleapis.com/pagespeedonline/v5/runPagespeed?$q" -TimeoutSec 180 -UseBasicParsing -OutFile $psiFile; break }
        catch {
          if ($_.Exception.Message -match "429" -and $try -lt 3) { Write-Host "  429 from PageSpeed, waiting $(30*$try)s..."; Start-Sleep -Seconds (30*$try) }
          else { if ($_.Exception.Message -match "429") { Write-Host "  PageSpeed quota exhausted: set `$env:PSI_KEY (free key from Google Cloud) or run with -SkipPsi" -ForegroundColor Yellow }; throw }
        }
      }
      $res = [IO.File]::ReadAllText($psiFile, [Text.Encoding]::UTF8) | ConvertFrom-Json
      $c = $res.lighthouseResult.categories
      Write-Host ("  {0}  perf {1} | seo {2} | a11y {3}" -f $p, [math]::Round($c.performance.score*100), [math]::Round($c.seo.score*100), [math]::Round($c.accessibility.score*100))
    } catch { Write-Host "  ! PSI failed for $u ($($_.Exception.Message))" -ForegroundColor Yellow }
    Start-Sleep -Seconds 5
  }
}

Write-Step "Done. Results in: $Out"
Write-Host "Next: python summarize.py `"$Out`"   (writes AUDIT-REPORT.md into that folder)"
