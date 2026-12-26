#!/usr/bin/env python3
"""Website Test mode for Zex 12 Agents: 12 agents check a public website URL
(server-side HTTP fetch, Floto-style report + Fix Prompt). SSRF-protected."""
import ipaddress, json, re, socket, subprocess, time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

AGENTS = [
    ("wstructure", "Structure Agent", "HTML basics, doctype, charset, page structure"),
    ("wseo", "SEO Agent", "Title, meta description, canonical, robots, sitemap, JSON-LD"),
    ("wlinks", "Links Agent", "Broken links and redirect chains"),
    ("wperf", "Performance Agent", "Load time, page size, requests, large images"),
    ("wmobile", "Mobile Fit Agent", "Viewport, responsive signals, tap targets"),
    ("wui", "UI & Design Agent", "Contrast signals, fonts, spacing consistency signals"),
    ("wa11y", "Accessibility Agent", "Alt text, labels, heading order, lang"),
    ("wsecurity", "Security Agent", "HTTPS, security headers, mixed content"),
    ("wcontent", "Content Agent", "Headings, text amount, duplicate/missing content"),
    ("wforms", "Forms & Buttons Agent", "Form labels, button text, input types"),
    ("wshare", "Sharing Agent", "Open Graph, Twitter cards, favicon, manifest"),
    ("werrors", "Errors Agent", "HTTP status, 404 handling, error signals"),
]
WEIGHTS = {"critical": 15, "high": 8, "medium": 3, "low": 1, "info": 0}
MAX_BYTES = 3 * 1024 * 1024


def F(agent, sev, title, evidence="", fix=""):
    return {"agent": agent, "severity": sev, "title": title, "file": "",
            "line": 0, "evidence": str(evidence)[:400], "fix": fix}


def check_public_url(url):
    u = urlparse(url)
    if u.scheme not in ("http", "https"):
        raise ValueError("Only http/https URLs can be tested")
    host = (u.hostname or "").lower()
    if not host or host in ("localhost",) or host.endswith(".local") or host.endswith(".internal"):
        raise ValueError("Local/internal addresses cannot be tested")
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        raise ValueError("Website host could not be resolved (DNS failed)")
    # IP-literal hosts must be public
    try:
        lit = ipaddress.ip_address(host)
        if not lit.is_global:
            raise ValueError("Private/internal IP addresses cannot be tested")
        return url
    except ValueError as e:
        if "cannot be tested" in str(e):
            raise
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        # 198.18.0.0/15 is this VM proxy's fake-DNS range for public hosts
        if ip in ipaddress.ip_network("198.18.0.0/15"):
            continue
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError("Private/internal IP addresses cannot be tested")
    return url


def fetch(url, max_bytes=MAX_BYTES, timeout=25, head=False):
    """curl fetch with redirect chain info. Returns dict."""
    check_public_url(url)
    cmd = ["curl", "-s", "-L", "--max-redirs", "5", "--max-time", str(timeout),
           "-A", "Zex12Agents-WebsiteQA/1.0", "-D", "-", "-o", "-",
           "-w", "\n__META__%{http_code}|%{time_total}|%{size_download}|%{url_effective}|%{num_redirects}"]
    if head:
        cmd.insert(2, "-I")
    cmd.append(url)
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, timeout=timeout + 15)
    raw = r.stdout
    meta = {}
    if b"__META__" in raw:
        raw, m = raw.rsplit(b"__META__", 1)
        parts = m.decode(errors="replace").strip().split("|")
        if len(parts) == 5:
            meta = {"status": int(parts[0]), "time": float(parts[1]),
                    "size": int(parts[2]), "final_url": parts[3], "redirects": int(parts[4])}
    # split headers/body (last header block)
    headers, body = {}, raw
    while body.startswith(b"HTTP/"):
        head_b, _, rest = body.partition(b"\r\n\r\n")
        if not rest:
            head_b, _, rest = body.partition(b"\n\n")
        headers = {}
        for ln in head_b.decode(errors="replace").splitlines()[1:]:
            if ":" in ln:
                k, v = ln.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        body = rest
        if not body.startswith(b"HTTP/"):
            break
    return {"status": meta.get("status", 0), "time": meta.get("time", round(time.time() - t0, 2)),
            "size": len(body), "final_url": meta.get("final_url", url),
            "redirects": meta.get("redirects", 0), "headers": headers,
            "body": body[:max_bytes], "truncated": len(body) > max_bytes}


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""; self._in_title = False
        self.meta = {}; self.links = []; self.images = []; self.headings = []
        self.forms = 0; self.inputs = []; self.buttons = []; self.labels_for = set()
        self.lang = ""; self.scripts = 0; self.styles = 0; self.text_len = 0
        self._skip = 0; self.jsonld = 0; self.canonical = ""; self.icon = ""
        self.manifest = ""; self.anchors_no_text = 0; self._a_text = None
        self.inline_font_sizes = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html": self.lang = a.get("lang", "")
        if tag == "title": self._in_title = True
        if tag in ("script", "style"):
            self._skip += 1
            if tag == "script":
                self.scripts += 1
                if a.get("type") == "application/ld+json": self.jsonld += 1
            else: self.styles += 1
        if tag == "meta":
            key = (a.get("name") or a.get("property") or a.get("charset") and "charset" or "").lower()
            if key: self.meta[key] = a.get("content", a.get("charset", ""))
        if tag == "link":
            rel = (a.get("rel") or "").lower()
            if rel == "canonical": self.canonical = a.get("href", "")
            if "icon" in rel: self.icon = a.get("href", "")
            if rel == "manifest": self.manifest = a.get("href", "")
            if rel == "stylesheet": self.styles += 1
        if tag == "a":
            self.links.append(a.get("href", "")); self._a_text = ""
        if tag == "img": self.images.append(a)
        if re.fullmatch(r"h[1-6]", tag): self.headings.append(int(tag[1]))
        if tag == "form": self.forms += 1
        if tag == "input": self.inputs.append(a)
        if tag == "button": self.buttons.append(a)
        if tag == "label" and a.get("for"): self.labels_for.add(a["for"])
        st = a.get("style", "")
        m = re.search(r"font-size\s*:\s*(\d+(?:\.\d+)?)px", st)
        if m: self.inline_font_sizes.append(float(m.group(1)))
    def handle_endtag(self, tag):
        if tag == "title": self._in_title = False
        if tag in ("script", "style") and self._skip: self._skip -= 1
        if tag == "a":
            if self._a_text is not None and not self._a_text.strip():
                self.anchors_no_text += 1
            self._a_text = None
    def handle_data(self, data):
        if self._in_title: self.title += data
        if self._a_text is not None: self._a_text += data
        if not self._skip: self.text_len += len(data.strip())


def run_website_qa(url):
    started = time.time()
    if not re.match(r"^https?://", url):
        url = "https://" + url
    check_public_url(url)
    main = fetch(url)
    html = main["body"].decode(errors="replace")
    p = Page()
    try: p.feed(html)
    except Exception: pass
    base = main["final_url"]
    origin = "{0.scheme}://{0.netloc}".format(urlparse(base))
    findings = []
    A = {a[0]: [] for a in AGENTS}
    def add(agent, sev, title, ev="", fix=""): A[agent].append(F(agent, sev, title, ev, fix))

    # 1 structure
    if not html.lstrip().lower().startswith("<!doctype html"):
        add("wstructure", "medium", "Missing <!DOCTYPE html>", html[:80], "Add <!DOCTYPE html> as the first line.")
    if "charset" not in p.meta:
        add("wstructure", "medium", "No charset meta tag", "", 'Add <meta charset="utf-8"> in <head>.')
    if not p.title.strip():
        add("wstructure", "critical", "Page has no <title>", base, "Add a clear <title> in <head>.")
    if main["truncated"]:
        add("wstructure", "low", "HTML larger than 3 MB (test truncated)", f"{main['size']} bytes", "Reduce page HTML size.")

    # 2 SEO
    t = p.title.strip()
    if t and not (15 <= len(t) <= 65):
        add("wseo", "medium", f"Title length {len(t)} chars (ideal 15-65)", t, "Keep title descriptive and under 65 characters.")
    desc = p.meta.get("description", "")
    if not desc:
        add("wseo", "high", "Missing meta description", "", 'Add <meta name="description" content="..."> (50-160 chars).')
    elif not (50 <= len(desc) <= 165):
        add("wseo", "low", f"Meta description length {len(desc)} (ideal 50-165)", desc[:120], "Adjust description length.")
    if not p.canonical:
        add("wseo", "medium", "Missing canonical link", "", 'Add <link rel="canonical" href="...">.')
    if not p.jsonld:
        add("wseo", "low", "No JSON-LD structured data", "", "Add schema.org JSON-LD for rich search results.")
    robots = fetch(origin + "/robots.txt", max_bytes=200_000, timeout=15)
    if robots["status"] != 200:
        add("wseo", "medium", "robots.txt missing or not reachable", f"HTTP {robots['status']}", "Add /robots.txt with sitemap line.")
    sitemap = fetch(origin + "/sitemap.xml", max_bytes=500_000, timeout=15)
    if sitemap["status"] != 200:
        add("wseo", "medium", "sitemap.xml missing", f"HTTP {sitemap['status']}", "Add /sitemap.xml and submit it in Search Console.")

    # 3 links (sample up to 25)
    seen, checked, broken = set(), 0, []
    for href in p.links:
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        full = urljoin(base, href)
        if full in seen: continue
        seen.add(full)
        if checked >= 25: break
        checked += 1
        try:
            r = fetch(full, max_bytes=50_000, timeout=12)
            if r["status"] >= 400:
                broken.append((full, r["status"]))
            elif r["redirects"] >= 3:
                add("wlinks", "low", "Long redirect chain", f"{full} ({r['redirects']} redirects)", "Link directly to the final URL.")
        except Exception as e:
            broken.append((full, str(e)[:60]))
    for full, st in broken[:10]:
        add("wlinks", "high", "Broken link", f"{full} -> {st}", "Fix or remove this link.")
    if checked and not broken:
        add("wlinks", "info", f"{checked} link(s) checked, none broken")

    # 4 performance
    if main["time"] > 3:
        add("wperf", "high", f"Slow first load: {main['time']}s", base, "Reduce page weight, enable caching/compression.")
    elif main["time"] > 1.5:
        add("wperf", "medium", f"Load time {main['time']}s (aim under 1.5s)", base, "Compress images, defer scripts.")
    else:
        add("wperf", "info", f"Load time {main['time']}s, HTML {main['size']//1024} KB")
    if main["size"] > 500_000:
        add("wperf", "medium", f"HTML page is {main['size']//1024} KB", "", "Move inline code to cached files, trim markup.")
    reqs = p.scripts + p.styles + len(p.images)
    if reqs > 60:
        add("wperf", "medium", f"Many resources on page (~{reqs} scripts/styles/images)", "", "Bundle and lazy-load below-fold media.")
    enc = main["headers"].get("content-encoding", "")
    if not enc and main["size"] > 50_000:
        add("wperf", "low", "No gzip/brotli compression header seen", "", "Enable compression on the host/CDN.")

    # 5 mobile
    vp = p.meta.get("viewport", "")
    if not vp:
        add("wmobile", "critical", "No viewport meta — page will not fit phones", "", 'Add <meta name="viewport" content="width=device-width, initial-scale=1">.')
    elif "width=device-width" not in vp:
        add("wmobile", "medium", "Viewport meta without width=device-width", vp, "Use width=device-width, initial-scale=1.")
    if "@media" not in html:
        add("wmobile", "medium", "No responsive @media CSS found in page", "", "Add media queries for phone widths.")
    small = [s for s in p.inline_font_sizes if s < 12]
    if small:
        add("wmobile", "low", f"{len(small)} inline font-size(s) under 12px", str(small[:5]), "Keep body text at least 14-16px on phones.")

    # 6 UI signals
    if "font-family" not in html:
        add("wui", "low", "No font-family found — default browser font", "", "Set a clean font stack.")
    colors = set(re.findall(r"#[0-9a-fA-F]{6}\b", html))
    if len(colors) > 40:
        add("wui", "low", f"Many different colors ({len(colors)}) — design may look inconsistent", "", "Use a small color palette with CSS variables.")
    if not A["wui"]:
        add("wui", "info", "Basic design signals look consistent (server-side check only)")

    # 7 accessibility
    if not p.lang:
        add("wa11y", "medium", "Missing lang attribute on <html>", "", 'Add lang="en" (or your language).')
    noalt = [i for i in p.images if not (i.get("alt") or "").strip()]
    if noalt:
        add("wa11y", "medium", f"{len(noalt)} image(s) without alt text", str([i.get("src","")[:60] for i in noalt[:3]]), "Add descriptive alt text to every image.")
    if p.headings and p.headings[0] != 1:
        add("wa11y", "low", "First heading is not H1", str(p.headings[:5]), "Start with one H1.")
    if p.headings.count(1) > 1:
        add("wa11y", "low", f"{p.headings.count(1)} H1 headings (ideal: 1)", "", "Keep one H1 per page.")
    unlabeled = [i for i in p.inputs if i.get("type", "text") not in ("hidden", "submit", "button")
                 and not i.get("aria-label") and i.get("id") not in p.labels_for and not i.get("placeholder")]
    if unlabeled:
        add("wa11y", "medium", f"{len(unlabeled)} input(s) without label", "", "Add <label> or aria-label to every input.")

    # 8 security
    if urlparse(base).scheme != "https":
        add("wsecurity", "critical", "Website is not on HTTPS", base, "Enable HTTPS (free via Cloudflare/Let's Encrypt).")
    for h, sev in [("strict-transport-security", "medium"), ("x-content-type-options", "low"),
                   ("x-frame-options", "low"), ("content-security-policy", "low")]:
        if h not in main["headers"]:
            add("wsecurity", sev, f"Missing security header: {h}", "", f"Add {h} header on the host/CDN.")
    mixed = re.findall(r'(?:src|href)="http://[^"]+"', html)
    if urlparse(base).scheme == "https" and mixed:
        add("wsecurity", "high", f"Mixed content: {len(mixed)} http:// resource(s) on HTTPS page", mixed[0][:100], "Load every resource over https.")

    # 9 content
    if p.text_len < 300:
        add("wcontent", "medium", f"Very little visible text ({p.text_len} chars)", "", "Add clear text explaining what the site offers (helps users and SEO).")
    if not p.headings:
        add("wcontent", "medium", "No headings (H1-H6) found", "", "Structure content with headings.")
    if "lorem ipsum" in html.lower():
        add("wcontent", "high", "Lorem ipsum placeholder text found", "", "Replace placeholder text with real content.")

    # 10 forms & buttons
    if p.forms:
        add("wforms", "info", f"{p.forms} form(s), {len(p.inputs)} input(s) found")
    if p.anchors_no_text:
        add("wforms", "low", f"{p.anchors_no_text} link(s) with no visible text", "", "Give every link/button clear text or aria-label.")

    # 11 sharing
    for key, label in [("og:title", "og:title"), ("og:description", "og:description"), ("og:image", "og:image")]:
        if key not in p.meta:
            add("wshare", "medium", f"Missing {label} (link preview will look poor)", "", f'Add <meta property="{key}" content="...">.')
    if "twitter:card" not in p.meta:
        add("wshare", "low", "Missing twitter:card meta", "", 'Add <meta name="twitter:card" content="summary">.')
    if not p.icon:
        add("wshare", "medium", "No favicon link found", "", 'Add <link rel="icon" href="/favicon.ico">.')
    if not p.manifest:
        add("wshare", "low", "No web app manifest", "", "Add manifest.json for installable/PWA support.")

    # 12 errors
    if main["status"] >= 400:
        add("werrors", "critical", f"Homepage returns HTTP {main['status']}", base, "Fix the server error.")
    elif main["redirects"]:
        add("werrors", "info", f"Homepage redirects {main['redirects']} time(s) to {base}")
    nf = fetch(origin + "/zex-qa-nonexistent-page-404-check", max_bytes=100_000, timeout=15)
    if nf["status"] == 200:
        add("werrors", "medium", "Missing pages return HTTP 200 (soft 404)", nf["final_url"], "Return a real 404 status for missing pages.")
    elif nf["status"] == 404:
        add("werrors", "info", "404 handling correct (missing page returns 404)")

    for aid in A:
        if not A[aid]:
            A[aid].append(F(aid, "info", "No problems found by this agent"))
        findings.extend(A[aid])
    name_by_id = {a[0]: a[1] for a in AGENTS}
    for f in findings:
        f["agent_name"] = name_by_id[f["agent"]]
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    findings.sort(key=lambda f: (order[f["severity"]], f["agent"]))
    counts = {s: sum(1 for f in findings if f["severity"] == s) for s in order}
    score = max(0, 100 - sum(WEIGHTS[s] * counts[s] for s in counts))
    verdict = ("Not ready — fix Critical problems first" if counts["critical"] else
               "Working with problems — fix High issues" if counts["high"] else
               "Mostly good — polish Medium issues" if counts["medium"] else "Looks good")
    agent_status = [{"id": aid, "name": name, "role": role, "status": "done",
                     "counts": {s: sum(1 for f in A[aid] if f["severity"] == s) for s in order},
                     "seconds": 0} for aid, name, role in AGENTS]
    report = {
        "project_name": p.title.strip() or base, "has_project": True, "kind": "website",
        "url": url, "final_url": base, "http_status": main["status"],
        "files": checked, "scenes": len(p.headings), "scripts": p.scripts,
        "images": len(p.images), "godot_version": "", "engine_ran": False, "engine_exit": None,
        "engine_log_tail": "", "score": score, "verdict": verdict, "counts": counts,
        "agents": agent_status, "findings": findings,
        "seconds": round(time.time() - started, 1),
        "limits": [
            "Server-side HTTP checks only: no real browser rendering, screenshot or console-log judgement.",
            "Links checked: up to 25 per test. Login-only pages cannot be tested.",
        ],
    }
    lines = ["You are fixing my website. The Zex 12 Agents Website QA tested it and found the problems below.",
             "Fix every Critical and High problem first, then Medium. Do not break existing working pages.", "",
             f"Website: {base} | Score: {score}/100 | Verdict: {verdict}", ""]
    n = 0
    for f in findings:
        if f["severity"] == "info": continue
        n += 1
        lines.append(f"{n}. [{f['severity'].upper()}] {f['title']}")
        if f["evidence"]: lines.append(f"   Evidence: {f['evidence']}")
        if f["fix"]: lines.append(f"   Fix: {f['fix']}")
    lines += ["", "After fixing, list what you changed and what still needs manual testing in a real browser and on a phone."]
    report["fix_prompt"] = "\n".join(lines)
    return report


if __name__ == "__main__":
    import sys
    print(json.dumps(run_website_qa(sys.argv[1]), indent=1)[:3000])
