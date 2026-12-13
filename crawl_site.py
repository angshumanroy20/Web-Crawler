"""
Full-site crawler: discovers every internal page and records, page by page,
which links each page contains. Traverses from the homepage through all internal links
and subdomains until every link in the complete website is fetched.

Install:  pip install requests beautifulsoup4 lxml
Run:      python crawl_site.py https://example.com
          python crawl_site.py https://example.com 50
          python crawl_site.py https://example.com --unlimited
          python crawl_site.py https://example.com --login
          python crawl_site.py https://example.com --cookie "sessionid=abc123" --ignore-robots
          python crawl_site.py https://example.com --cookies-file cookies.json --ignore-robots
Output:   site_map.json  (page-wise structure)
          pages.csv      (flat list for spreadsheets)
"""
import argparse
import csv
import json
import os
import re
import sys
import threading
import time

_PW_LAUNCH_LOCK = threading.Lock()
from collections import deque
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urldefrag, urlunparse
from urllib.robotparser import RobotFileParser

import requests
import urllib3
from bs4 import BeautifulSoup

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

from database import (
    DEFAULT_DB_PATH,
    export_to_csv as db_export_to_csv,
    record_page as db_record_page,
    start_run as db_start_run,
)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
DEFAULT_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Upgrade-Insecure-Requests": "1",
}
DEFAULT_DELAY = 0.5
DEFAULT_MAX_PAGES = 10000

TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "fbclid", "gclid", "msclkid", "mc_eid", "_ga"
}

SKIP_EXT = (
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".zip", ".mp4",
    ".mp3", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".css", ".js",
    ".ico", ".woff", ".woff2", ".xml", ".rss", ".atom", ".gz", ".tar", ".tgz",
)

TWO_PART_TLDS = {
    "co.uk", "org.uk", "me.uk", "ac.uk", "gov.uk",
    "com.au", "net.au", "org.au", "edu.au", "gov.au",
    "co.nz", "org.nz", "ac.nz", "govt.nz",
    "co.jp", "ne.jp", "ac.jp", "ed.jp", "go.jp",
    "co.in", "net.in", "org.in", "gen.in", "firm.in", "ind.in",
    "ac.in", "edu.in", "ernet.in", "res.in", "gov.in", "mil.in", "nic.in",
    "edu.bd", "ac.bd", "edu.pk", "edu.sg", "com.sg", "org.sg",
    "edu.my", "edu.cn", "edu.hk", "edu.tw", "co.za", "ac.za",
    "com.br", "org.br", "com.mx", "org.mx",
}

# URLs or query patterns that could terminate session or trigger destructive actions
DANGEROUS_PATTERNS = (
    "/logout", "/signout", "/sign-out", "/log-out", "/exit",
    "logout=1", "action=logout", "auth/logout",
    "/delete", "/remove", "/cancel", "/unsubscribe",
    "/account/delete", "/users/delete"
)

_LOGIN_EXACT_SEGMENTS = {
    "login", "signin", "sign-in", "sign_in", "log-in", "logon", "auth",
    "authenticate", "sso", "cas", "oauth", "oauth2", "saml", "adfs",
    "shibboleth", "wp-login", "wp-login.php", "wp-admin", "forgot-password",
    "forgot_password", "reset-password", "reset_password", "recover-password",
    "change-password", "signup", "sign-up", "sign_up",
}
_LOGIN_COMPOUND_RE = re.compile(
    r"^(?:(?:student|faculty|staff|employee|user|users|member|alumni|parent|candidate|applicant|admin|erp|lms|moodle|portal|webmail|mail)[-_.]?)?"
    r"(?:login|signin|sign-in|sign_in|logon|auth|authenticate)"
    r"(?:[-_.]?(?:page|portal|form|index))?(?:\.(?:php|aspx?|jsp|jsf|do|cfm|cgi|html?))?$",
    re.IGNORECASE,
)
_LOGIN_TITLE_RE = re.compile(
    r"\b(log\s*in|sign\s*in|login|signin|sso|single\s*sign[-\s]*on|authentication|student\s*portal\s*login|erp\s*login)\b",
    re.IGNORECASE,
)
_BLOCK_OR_ERROR_TITLES = (
    "just a moment", "attention required", "access denied", "403 forbidden",
    "privacy error", "your connection is not private", "this site can't be reached",
    "security risk", "certificate error",
)


def _extract_meta_refresh_url(html_text, current_url):
    """Extracts redirect URL from <meta http-equiv='refresh' content='0;url=...'> if present."""
    if not html_text:
        return None
    m = re.search(
        r'<meta[^>]+http-equiv=["\']?refresh["\']?[^>]*content=["\']?\s*\d*\s*;\s*url\s*=\s*([^"\'>\s]+)["\']?',
        html_text,
        re.IGNORECASE,
    )
    if not m:
        m = re.search(
            r'<meta[^>]+content=["\']?\s*\d*\s*;\s*url\s*=\s*([^"\'>\s]+)["\']?[^>]*http-equiv=["\']?refresh["\']?',
            html_text,
            re.IGNORECASE,
        )
    if m:
        target = m.group(1).strip().strip("'\"")
        if target:
            return urljoin(current_url, target)
    return None


def is_login_url(url):
    """Returns True if URL clearly targets a login/SSO/auth portal page."""
    if not url:
        return False
    p = urlparse(url)
    path_lower = (p.path or "").lower()
    if path_lower in ("", "/"):
        return False
    segments = [s for s in path_lower.split("/") if s]
    for seg in segments:
        if seg in _LOGIN_EXACT_SEGMENTS or _LOGIN_COMPOUND_RE.match(seg):
            return True
    # Query redirect params paired with login/portal terms
    q_lower = (p.query or "").lower()
    if any(k in q_lower for k in ("returnurl=", "redirect_uri=", "login_required=")):
        if any(tok in path_lower for tok in ("login", "signin", "auth", "sso", "account", "portal")):
            return True
    return False


def is_login_wall_page(final_url, html_text, title="", is_root=False):
    """
    Detects whether a fetched/rendered page is an authentication/login gate rather than public content.
    Carefully avoids false positives on homepages with many public navigation links.
    """
    if final_url and not is_root and is_login_url(final_url):
        return True

    low_html = (html_text or "").lower()
    has_pw_field = bool(re.search(r'<input[^>]+type=["\']?password["\']?', low_html))
    if not has_pw_field:
        return False

    low_title = (title or "").strip().lower()
    if final_url and is_login_url(final_url):
        return True
    if _LOGIN_TITLE_RE.search(low_title):
        return True

    # Strip tags roughly to check if main body is short authentication form only
    visible_text = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>|<[^>]+>", " ", html_text or "", flags=re.IGNORECASE)
    visible_text = re.sub(r"\s+", " ", visible_text).strip()
    if len(visible_text) < 1600 and any(w in visible_text.lower() for w in ("password", "username", "sign in", "log in", "forgot password")):
        return True
    return False


def is_safe_link(url):
    """
    Filters out links that could log out the session or trigger destructive actions.
    Examines the path and query string against DANGEROUS_PATTERNS.
    """
    p = urlparse(url)
    target = f"{p.path}?{p.query}".lower()
    return not any(pat in target for pat in DANGEROUS_PATTERNS)


def load_cookies(session, cookie_str=None, cookies_file=None):
    """
    Loads cookies into the requests.Session from a raw string, JSON file, or Netscape cookies file.
    Supports:
      - Raw cookie string: 'name1=val1; name2=val2'
      - JSON list of cookie dicts (EditThisCookie, Cookie-Editor)
      - JSON dict of key-value pairs
      - Playwright storage_state format ({"cookies": [...]})
      - Netscape format text file
    """
    if cookie_str:
        for item in cookie_str.split(";"):
            item = item.strip()
            if not item:
                continue
            if "=" in item:
                name, val = item.split("=", 1)
                session.cookies.set(name.strip(), val.strip())

    if cookies_file:
        try:
            with open(cookies_file, "r", encoding="utf-8") as f:
                content = f.read().strip()
            if content.startswith("[") or content.startswith("{"):
                data = json.loads(content)
                if isinstance(data, list):
                    for c in data:
                        if isinstance(c, dict) and "name" in c and "value" in c:
                            session.cookies.set(
                                c["name"],
                                c["value"],
                                domain=c.get("domain", ""),
                                path=c.get("path", "/")
                            )
                elif isinstance(data, dict):
                    if "cookies" in data and isinstance(data["cookies"], list):
                        for c in data["cookies"]:
                            if isinstance(c, dict) and "name" in c and "value" in c:
                                session.cookies.set(
                                    c["name"],
                                    c["value"],
                                    domain=c.get("domain", ""),
                                    path=c.get("path", "/")
                                )
                    else:
                        for k, v in data.items():
                            session.cookies.set(str(k), str(v))
            else:
                for line in content.splitlines():
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    parts = line.split("\t")
                    if len(parts) >= 7:
                        session.cookies.set(parts[5], parts[6], domain=parts[0], path=parts[2])
        except Exception as e:
            print(f"[!] Error loading cookies from {cookies_file}: {e}")


STEALTH_INIT_SCRIPT = """
// 1. Remove automation indicators
Object.defineProperty(navigator, 'webdriver', {
    get: () => undefined,
});

// 2. Ensure chrome runtime object exists
if (!window.chrome) {
    window.chrome = { runtime: {} };
}

// 3. Neutralize anti-debugging / debugger pause loops triggered on tab switch
const _origFunction = window.Function;
window.Function = function(...args) {
    if (args.length > 0 && typeof args[args.length - 1] === 'string') {
        const src = args[args.length - 1];
        if (src.includes('debugger')) {
            return function() {};
        }
    }
    return _origFunction.apply(this, args);
};

const _origEval = window.eval;
window.eval = function(code) {
    if (typeof code === 'string' && code.includes('debugger')) {
        return undefined;
    }
    return _origEval.apply(this, arguments);
};
"""


def interactive_browser_login(start_url, profile_dir=".browser_profile", save_cookies_file="cookies.json"):
    """
    Opens a real Chrome / Edge browser window via Playwright with a persistent user data directory.
    Uses real system Chrome (channel='chrome') and masks automation indicators to allow
    Google OAuth ('Continue with Google') and neutralize anti-debugging tab-freeze traps.
    Saves the session state to cookies.json and storage_state.json for all future crawl runs.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[!] Playwright is required for browser login. Run: pip install playwright && playwright install chromium")
        return None

    print("\n" + "=" * 70)
    print("  [BROWSER LOGIN MODE]")
    print(f"  Target: {start_url}")
    print("  A browser window is opening. Please log in to your account.")
    print("=" * 70)

    cookies = []
    with sync_playwright() as p:
        context = None
        # Try real system Google Chrome first (bypasses Google's 'browser not secure' OAuth block)
        for channel in ["chrome", "msedge", None]:
            try:
                kwargs = {
                    "user_data_dir": profile_dir,
                    "headless": False,
                    "viewport": {"width": 1280, "height": 820},
                    "args": [
                        "--disable-blink-features=AutomationControlled",
                        "--disable-dev-shm-usage",
                        "--disable-infobars",
                        "--disable-popup-blocking",
                    ],
                    "ignore_default_args": ["--enable-automation"],
                }
                if channel:
                    kwargs["channel"] = channel
                context = p.chromium.launch_persistent_context(**kwargs)
                if channel:
                    print(f"[*] Using installed {channel.capitalize()} browser (Google OAuth enabled).")
                break
            except Exception:
                continue

        if not context:
            print("[!] Failed to launch browser window.")
            return None

        # Inject stealth script
        context.add_init_script(STEALTH_INIT_SCRIPT)

        # Attach CDP to V8 engine to ignore all 'debugger;' traps and prevent tab freezing
        def disable_v8_debugger(target_page):
            try:
                cdp = context.new_cdp_session(target_page)
                cdp.send("Debugger.disable")
            except Exception:
                pass

        page = context.pages[0] if context.pages else context.new_page()
        disable_v8_debugger(page)
        context.on("page", disable_v8_debugger)

        try:
            page.goto(start_url, wait_until="commit", timeout=45000)
        except Exception as e:
            print(f"[*] Navigating to {start_url}: {e}")

        print("\n" + "-" * 70)
        print(">>> Option A: Complete login in the opened browser, then press [ENTER].")
        print(">>> Option B: If mkissa.to anti-bot blocks the Google popup, log into")
        print("              mkissa.to in your normal browser, copy your cookies, and PASTE HERE:")
        print("-" * 70)
        user_input = ""
        try:
            user_input = input(">>> Press [ENTER] when logged in (or paste cookie string): ").strip()
        except (EOFError, KeyboardInterrupt):
            pass

        if user_input and "=" in user_input:
            cookies = []
            parsed_host = urlparse(start_url).netloc.split(":")[0]
            for item in user_input.split(";"):
                item = item.strip()
                if "=" in item:
                    k, v = item.split("=", 1)
                    cookies.append({
                        "name": k.strip(),
                        "value": v.strip(),
                        "domain": parsed_host,
                        "path": "/"
                    })
            try:
                context.close()
            except Exception:
                pass
        else:
            cookies = context.cookies()
            context.storage_state(path="storage_state.json")
            context.close()

    if cookies:
        with open(save_cookies_file, "w", encoding="utf-8") as f:
            json.dump(cookies, f, indent=2)
        print(f"\n[*] Success! Captured {len(cookies)} cookies.")
        print(f"[*] Saved to '{save_cookies_file}' and 'storage_state.json'.")
        print("[*] These credentials will be automatically reused for this and future runs.\n")
        return save_cookies_file
    return None


def extract_base_domain(host):
    """
    Extracts the root domain (e.g., 'wikipedia.org' from 'www.wikipedia.org' or 'en.wikipedia.org').
    Handles common two-part public suffixes like .co.uk or .org.in.
    """
    host = host.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    parts = host.split(".")
    if all(p.isdigit() for p in parts):
        return host
    if len(parts) >= 3:
        last_two = f"{parts[-2]}.{parts[-1]}"
        if last_two in TWO_PART_TLDS and len(parts) >= 3:
            return ".".join(parts[-3:])
        return ".".join(parts[-2:])
    return host


def normalize(url):
    """Drops fragments and tracking query params, normalizes path and query order."""
    url, _ = urldefrag(url)
    p = urlparse(url)
    path = p.path.rstrip("/") or "/"
    if p.query:
        query_pairs = [
            (k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
            if k.lower() not in TRACKING_PARAMS
        ]
        query_pairs.sort()
        clean_query = urlencode(query_pairs)
    else:
        clean_query = ""
    return urlunparse((p.scheme, p.netloc.lower(), path, "", clean_query, ""))


def same_site(url, base_domain, include_subdomains=True):
    """
    Checks if a URL belongs to the target site.
    If include_subdomains is True, matches base_domain and any *.base_domain.
    If False, strictly matches only the exact host (ignoring 'www.').
    """
    host = urlparse(url).netloc.lower().split(":")[0]
    if not host:
        return False
    if include_subdomains:
        return host == base_domain or host.endswith("." + base_domain)
    else:
        strip = lambda h: h[4:] if h.startswith("www.") else h
        return strip(host) == strip(base_domain)


def check_robots(url, session, robots_cache, insecure_hosts=None):
    """Checks robots.txt for the specific host, tolerating SSL cert issues and WAF 403s on /robots.txt."""
    parsed = urlparse(url)
    scheme = parsed.scheme or "https"
    host = parsed.netloc.lower().split(":")[0]

    if host not in robots_cache:
        rp = RobotFileParser()
        robots_url = f"{scheme}://{host}/robots.txt"
        rp.set_url(robots_url)
        verify_ssl = not (insecure_hosts and host in insecure_hosts)
        try:
            try:
                r_rob = session.get(robots_url, timeout=8, verify=verify_ssl)
            except requests.exceptions.SSLError:
                if insecure_hosts is not None:
                    insecure_hosts.add(host)
                r_rob = session.get(robots_url, timeout=8, verify=False)
            if r_rob.ok and "text/html" not in (r_rob.headers.get("Content-Type", "").lower()):
                rp.parse(r_rob.text.splitlines())
            else:
                # 401/403 on robots.txt from WAF/Cloudflare or HTML error page -> allow public crawl
                rp.allow_all = True
        except Exception:
            rp.allow_all = True
        robots_cache[host] = rp

    return robots_cache[host].can_fetch(USER_AGENT, url)


def sitemap_urls(session, base, base_domain, include_subdomains=True, insecure_hosts=None):
    """Seed the queue from sitemap.xml if one exists (finds orphan pages)."""
    found = []
    host = urlparse(base).netloc.lower().split(":")[0]
    verify_ssl = not (insecure_hosts and host in insecure_hosts)

    def _get(u):
        try:
            return session.get(u, timeout=8, verify=verify_ssl)
        except requests.exceptions.SSLError:
            if insecure_hosts is not None:
                insecure_hosts.add(host)
            return session.get(u, timeout=8, verify=False)

    try:
        r = _get(urljoin(base, "/sitemap.xml"))
        if r.ok:
            soup = BeautifulSoup(r.text, "xml")
            locs = [l.text.strip() for l in soup.find_all("loc")]
            for loc in locs[:50]:
                if loc.endswith(".xml"):
                    try:
                        sub = _get(loc)
                        found += [l.text.strip() for l in BeautifulSoup(sub.text, "xml").find_all("loc")]
                    except Exception:
                        pass
                else:
                    found.append(loc)
    except Exception:
        pass
    return [u for u in found if same_site(u, base_domain, include_subdomains)]


def crawl(
    start_url,
    max_pages=DEFAULT_MAX_PAGES,
    include_subdomains=True,
    delay=DEFAULT_DELAY,
    ignore_robots=False,
    cookie=None,
    cookies_file=None,
    custom_headers=None,
    db_path=DEFAULT_DB_PATH,
    run_id=None,
    batch_id=None,
    report_dir=None,
    on_progress=None,
    cancel_event=None,
):
    if not start_url.startswith(("http://", "https://")):
        start_url = "https://" + start_url
    start_url = normalize(start_url)
    parsed_start = urlparse(start_url)
    raw_host = parsed_start.netloc.lower()

    if include_subdomains:
        base_domain = extract_base_domain(raw_host)
    else:
        base_domain = raw_host[4:] if raw_host.startswith("www.") else raw_host

    def emit(msg, **extra):
        if on_progress:
            try:
                on_progress({"message": msg, **extra})
            except Exception:
                pass

    if not run_id:
        try:
            run_id = db_start_run(
                start_url,
                base_domain,
                db_path=db_path,
                batch_id=batch_id,
                report_dir=report_dir,
                status="crawling",
            )
            print(f"[*] Initialized database audit run: {run_id} ({db_path})")
        except Exception as dbe:
            print(f"[!] Warning: database init failed: {dbe}")
    else:
        try:
            from database import update_run_status
            update_run_status(run_id, "crawling", report_dir=report_dir, db_path=db_path)
        except Exception:
            pass

    emit(f"Starting crawl at {start_url}", stage="crawling", run_id=run_id, pages_crawled=0, queued=1)

    print(f"[*] Starting crawl at: {start_url}")
    print(f"[*] Target domain: {base_domain} (include subdomains: {include_subdomains})")
    limit_str = f"{max_pages} pages" if max_pages and max_pages > 0 else "unlimited"
    print(f"[*] Max pages limit: {limit_str}, Politeness delay: {delay}s")

    has_credentials = bool(cookie or cookies_file or custom_headers)

    session = requests.Session()
    session.headers.update(DEFAULT_HEADERS)

    if custom_headers:
        for h in custom_headers:
            if ":" in h:
                k, v = h.split(":", 1)
                session.headers[k.strip()] = v.strip()
                print(f"[*] Injected custom header: {k.strip()}")

    if cookie or cookies_file:
        load_cookies(session, cookie_str=cookie, cookies_file=cookies_file)
        print(f"[*] Injected session cookies ({len(session.cookies)} cookies loaded)")

    if ignore_robots:
        print("[*] robots.txt compliance is DISABLED (--ignore-robots active)\n")
    else:
        print("[*] robots.txt compliance is ENABLED\n")

    if not has_credentials:
        print("[*] No authentication credentials provided: login/SSO pages will be skipped automatically.\n")

    robots_cache = {}
    insecure_ssl_hosts = set()
    use_playwright_site = False
    pw_ctx_holder = {"pw": None, "browser": None, "context": None, "page": None}

    def _close_pw():
        for k in ("context", "browser", "pw"):
            obj = pw_ctx_holder.get(k)
            if obj is not None:
                try:
                    if k == "pw":
                        obj.stop()
                    else:
                        obj.close()
                except Exception:
                    pass
                pw_ctx_holder[k] = None
        pw_ctx_holder["page"] = None

    def _get_pw_page():
        if pw_ctx_holder["page"] is not None:
            try:
                if not pw_ctx_holder["page"].is_closed():
                    return pw_ctx_holder["page"]
            except Exception:
                pass
        from playwright.sync_api import sync_playwright

        if pw_ctx_holder["pw"] is None:
            with _PW_LAUNCH_LOCK:
                pw_ctx_holder["pw"] = sync_playwright().start()
                pw = pw_ctx_holder["pw"]
                browser = None
                launch_args = [
                    "--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu",
                    "--disable-extensions", "--mute-audio", "--disable-background-networking",
                ]
                for channel in (None, "chrome", "msedge"):
                    try:
                        browser = pw.chromium.launch(headless=True, channel=channel, args=launch_args) if channel else pw.chromium.launch(headless=True, args=launch_args)
                        break
                    except Exception:
                        continue
                if browser is None:
                    browser = pw.chromium.launch(headless=True, args=launch_args)
            pw_ctx_holder["browser"] = browser
            context = browser.new_context(ignore_https_errors=True, user_agent=USER_AGENT)
            pw_ctx_holder["context"] = context
            if cookie or cookies_file:
                try:
                    from wcag_scan import load_playwright_cookies
                    ck = load_playwright_cookies(cookie_str=cookie, cookies_file=cookies_file, default_url=start_url)
                    if ck:
                        context.add_cookies(ck)
                except Exception:
                    pass
        page_obj = pw_ctx_holder["context"].new_page()
        page_obj.set_default_timeout(20000)
        try:
            page_obj.add_init_script("Object.defineProperty(navigator, 'webdriver', { get: () => undefined });")
        except Exception:
            pass
        page_obj.on("dialog", lambda d: d.dismiss() if hasattr(d, "dismiss") else None)
        pw_ctx_holder["page"] = page_obj
        return page_obj

    def _fetch_via_playwright(target_url):
        try:
            pg = _get_pw_page()
            resp_pw = None
            try:
                resp_pw = pg.goto(target_url, wait_until="domcontentloaded", timeout=22000)
            except Exception as nav_exc:
                if "timeout" in str(nav_exc).lower():
                    try:
                        cur_u = pg.url or ""
                        if cur_u.startswith(("chrome-error://", "about:neterror")) or len(pg.content() or "") < 300:
                            raise nav_exc
                    except Exception:
                        raise nav_exc
                else:
                    raise nav_exc
            try:
                pg.wait_for_load_state("load", timeout=4000)
            except Exception:
                pass
            # If page is a client-side meta-refresh or Angular/React/Vue SPA hydrating links, wait briefly for rendered links
            try:
                if pg.locator("a[href]").count() <= 2:
                    try:
                        pg.wait_for_load_state("networkidle", timeout=7000)
                    except Exception:
                        pass
                    if pg.locator("a[href]").count() <= 2:
                        try:
                            pg.wait_for_function("() => document.querySelectorAll('a[href]').length > 2", timeout=4000)
                        except Exception:
                            pass
                else:
                    pg.wait_for_timeout(350)
            except Exception:
                pass
            cur_url = pg.url or target_url
            if cur_url.startswith(("chrome-error://", "about:neterror")):
                return None, cur_url, "", "", "Browser security/network error page"
            st_code = resp_pw.status if resp_pw else 200
            html_content = pg.content()
            pg_title = ""
            try:
                pg_title = (pg.title() or "").strip()
            except Exception:
                pass
            if any(bt in pg_title.lower() for bt in _BLOCK_OR_ERROR_TITLES) and len(html_content) < 6000:
                return None, cur_url, "", pg_title, f"Blocked or error page ({pg_title})"
            return st_code, cur_url, html_content, pg_title, None
        except Exception as pwe:
            _close_pw()
            return None, target_url, "", "", str(pwe)

    def _extract_links_and_meta(html_text, raw_final_url, cur_depth, source_url, allowed_domain):
        soup = BeautifulSoup(html_text or "", "html.parser")
        title_str = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
        base_tag = soup.find("base", href=True)
        resolve_base = urljoin(raw_final_url, base_tag["href"].strip()) if base_tag else raw_final_url

        found_internal, found_external = set(), set()
        raw_hrefs = []
        for tag in soup.find_all(["a", "area"], href=True):
            raw_hrefs.append(tag["href"])
        for tag in soup.find_all(["iframe", "frame"], src=True):
            raw_hrefs.append(tag["src"])

        for raw_href in raw_hrefs:
            href = (raw_href or "").strip()
            if not href or href.startswith(("mailto:", "tel:", "javascript:", "#", "data:")):
                continue
            joined_url, _ = urldefrag(urljoin(resolve_base, href))
            norm_link = normalize(joined_url)
            parsed_link = urlparse(norm_link)
            if parsed_link.scheme not in ("http", "https"):
                continue
            if same_site(norm_link, allowed_domain, include_subdomains):
                if norm_link.lower().endswith(SKIP_EXT):
                    continue
                if not is_safe_link(norm_link):
                    continue
                if not has_credentials and is_login_url(norm_link):
                    continue
                found_internal.add(norm_link)
                if norm_link not in seen:
                    seen.add(norm_link)
                    # Preserve original joined URL (including directory trailing '/') so relative .php/.html links resolve cleanly
                    queue.append((joined_url, cur_depth + 1, source_url))
            else:
                found_external.add(norm_link)
        return title_str, sorted(found_internal), sorted(found_external)

    queue = deque([(start_url, 0, None)])  # (url, depth, found_on)
    seen = {start_url}

    # Optionally seed with sitemap (skipping login/SSO links when unauthenticated)
    for u in sitemap_urls(session, start_url, base_domain, include_subdomains, insecure_hosts=insecure_ssl_hosts):
        n = normalize(u)
        if same_site(n, base_domain, include_subdomains) and is_safe_link(n) and (has_credentials or not is_login_url(n)) and n not in seen:
            seen.add(n)
            queue.append((n, 1, "sitemap.xml"))

    pages = {}

    try:
        while queue:
            if cancel_event and cancel_event.is_set():
                print("\n[!] Crawl cancelled by user.")
                emit("Crawl cancelled by user.", stage="cancelled", pages_crawled=len(pages), queued=len(queue))
                break

            if max_pages and max_pages > 0 and len(pages) >= max_pages:
                print(f"\n[!] Reached page limit ({max_pages}). Stopping crawl.")
                break

            url, depth, parent = queue.popleft()

            # Pre-fetch skip for login/SSO pages when no credentials were provided
            if not has_credentials and depth > 0 and is_login_url(url):
                print(f"[-] [Skipped login URL - no credentials] {url}")
                emit(f"Skipped login URL (no credentials): {url}", stage="crawling", pages_crawled=len(pages), queued=len(queue))
                continue

            if not ignore_robots and not check_robots(url, session, robots_cache, insecure_hosts=insecure_ssl_hosts):
                blocked_rec = {"url": url, "depth": depth, "status": "blocked_by_robots", "found_on": parent}
                pages[url] = blocked_rec
                if run_id:
                    try:
                        db_record_page(run_id, blocked_rec, db_path=db_path)
                    except Exception:
                        pass
                print(f"[-] [robots.txt disallowed] {url}")
                continue

            t0 = time.time()
            resp = None
            err_msg = None
            pw_status = None
            pw_final_url = None
            pw_html = None
            pw_title = ""

            if not use_playwright_site:
                req_host = urlparse(url).netloc.lower().split(":")[0]
                verify_ssl = req_host not in insecure_ssl_hosts
                max_retries = 2
                for attempt in range(max_retries):
                    try:
                        resp = session.get(url, timeout=18, allow_redirects=True, verify=verify_ssl)
                        if resp.status_code in (429, 502, 503, 504) and attempt < max_retries - 1:
                            retry_after = resp.headers.get("Retry-After")
                            sleep_time = float(retry_after) if retry_after and retry_after.isdigit() else 1.5
                            print(f"  [!] HTTP {resp.status_code} on {url}. Retrying in {sleep_time:.1f}s...")
                            time.sleep(sleep_time)
                            continue
                        break
                    except requests.exceptions.SSLError:
                        insecure_ssl_hosts.add(req_host)
                        verify_ssl = False
                        try:
                            resp = session.get(url, timeout=18, allow_redirects=True, verify=False)
                            print(f"  [*] Bypassed invalid/self-signed SSL cert for {req_host}")
                            break
                        except Exception as e2:
                            err_msg = str(e2)
                            break
                    except (requests.Timeout, requests.ConnectionError) as e:
                        if attempt < max_retries - 1:
                            time.sleep(1.0)
                        else:
                            err_msg = str(e)
                            # On HTTPS homepage connection refusal/timeout, try HTTP scheme fallback once
                            if depth == 0 and url.startswith("https://"):
                                try:
                                    http_alt = "http://" + url[len("https://"):]
                                    resp = session.get(http_alt, timeout=18, allow_redirects=True, verify=False)
                                    err_msg = None
                                    print(f"  [*] Fallback to HTTP succeeded for {http_alt}")
                                except Exception:
                                    pass
                            break
                    except requests.RequestException as e:
                        err_msg = str(e)
                        break

                # Follow <meta http-equiv="refresh"> client redirects (e.g. / -> /site/) transparently
                for _hop in range(2):
                    if resp is not None and resp.status_code == 200:
                        pre_body = resp.text or ""
                        meta_redir = _extract_meta_refresh_url(pre_body, resp.url)
                        if meta_redir and meta_redir != resp.url:
                            non_sc = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", "", pre_body, flags=re.IGNORECASE)
                            vis_len = len(re.sub(r"<[^>]+>", " ", non_sc).strip())
                            if vis_len < 300:
                                try:
                                    m_host = urlparse(meta_redir).netloc.lower().split(":")[0]
                                    resp = session.get(meta_redir, timeout=18, allow_redirects=True, verify=(m_host not in insecure_ssl_hosts))
                                    continue
                                except requests.exceptions.SSLError:
                                    insecure_ssl_hosts.add(m_host)
                                    resp = session.get(meta_redir, timeout=18, allow_redirects=True, verify=False)
                                    continue
                                except Exception:
                                    break
                    break

                # Fallback to headless Playwright if WAF/Cloudflare/403 blocked or root SPA/redirect has <=1 links
                need_pw = False
                if resp is None:
                    need_pw = True
                elif resp.status_code in (403, 406, 429, 503):
                    need_pw = True
                elif depth == 0 and resp.status_code == 200:
                    pre_html = resp.text or ""
                    low_pre = pre_html.lower()
                    soup_pre = BeautifulSoup(pre_html, "html.parser")
                    pre_links = len(soup_pre.find_all("a", href=True))
                    pre_title = ((soup_pre.title.string or "") if soup_pre.title else "").lower()
                    non_script_html = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", "", low_pre, flags=re.IGNORECASE)
                    visible_txt_len = len(re.sub(r"<[^>]+>", " ", non_script_html).strip())
                    has_spa_shell = (
                        any(m in low_pre for m in ("just a moment", "enable javascript", "window.location"))
                        or bool(re.search(r'<div[^>]+id=["\']?(?:root|app|__next)["\']?[^>]*>|<app-root[^>]*>', non_script_html))
                    )
                    looks_unrendered_js = (pre_links <= 1 and visible_txt_len < 150)
                    if has_spa_shell or looks_unrendered_js or any(bt in pre_title for bt in _BLOCK_OR_ERROR_TITLES):
                        need_pw = True

                if need_pw:
                    emit(f"Using headless Chromium fallback for {url} (WAF/SSL/JS rendering)...", stage="crawling", pages_crawled=len(pages), queued=len(queue))
                    pw_status, pw_final_url, pw_html, pw_title, pw_err = _fetch_via_playwright(url)
                    if pw_status and 200 <= pw_status < 400 and pw_html:
                        use_playwright_site = True
                        err_msg = None
                    elif resp is None and pw_err:
                        err_msg = pw_err
            else:
                pw_status, pw_final_url, pw_html, pw_title, pw_err = _fetch_via_playwright(url)
                if pw_err:
                    err_msg = pw_err

            resp_time_ms = round((time.time() - t0) * 1000, 2)

            if pw_html is not None and pw_status is not None:
                status_val = pw_status
                raw_final_url = urldefrag(pw_final_url or url)[0]
                final = normalize(raw_final_url)
                html_body = pw_html
                ctype = "text/html; charset=utf-8"
            elif resp is not None:
                status_val = resp.status_code
                raw_final_url = urldefrag(resp.url or url)[0]
                final = normalize(raw_final_url)
                html_body = resp.text or ""
                ctype = resp.headers.get("Content-Type", "")
                if not ctype and "<html" in html_body[:400].lower():
                    ctype = "text/html"
            else:
                err_rec = {"url": url, "depth": depth, "status": f"error: {err_msg}", "found_on": parent, "response_time_ms": resp_time_ms}
                pages[url] = err_rec
                if run_id:
                    try:
                        db_record_page(run_id, err_rec, db_path=db_path)
                    except Exception:
                        pass
                print(f"[!] [error] {url}: {err_msg}")
                emit(f"[!] Crawl error on {url}: {err_msg}", stage="crawling", pages_crawled=len(pages), queued=len(queue))
                continue

            # If root page redirected to a canonical host (e.g. www -> portal or alternate institutional domain), adapt base_domain
            if depth == 0 and final and not same_site(final, base_domain, include_subdomains):
                fin_host = urlparse(final).netloc.lower()
                if fin_host and not is_login_url(final):
                    base_domain = extract_base_domain(fin_host) if include_subdomains else (fin_host[4:] if fin_host.startswith("www.") else fin_host)

            is_html = ("text/html" in ctype.lower() or "application/xhtml" in ctype.lower() or "<html" in html_body[:400].lower())
            page_title = pw_title
            if not page_title and is_html:
                m_t = re.search(r"<title[^>]*>(.*?)</title>", html_body, re.IGNORECASE | re.DOTALL)
                if m_t:
                    page_title = re.sub(r"\s+", " ", m_t.group(1)).strip()

            # Detect login gate / auth redirect when no credentials were provided
            if not has_credentials and is_html and is_login_wall_page(final, html_body, title=page_title, is_root=(depth == 0)):
                if depth == 0:
                    skip_rec = {
                        "url": url,
                        "final_url": final,
                        "depth": depth,
                        "status": "skipped_login",
                        "found_on": parent,
                        "title": page_title or "Login Page (Skipped)",
                        "content_type": ctype,
                        "response_time_ms": resp_time_ms,
                        "body_sample": "",
                        "internal_links": [],
                        "external_links": [],
                    }
                    pages[url] = skip_rec
                    if run_id:
                        try:
                            db_record_page(run_id, skip_rec, db_path=db_path)
                        except Exception:
                            pass
                print(f"[-] [Skipped login page - no credentials] {url} -> {final}")
                emit(f"Skipped login page (no credentials): {final}", stage="crawling", pages_crawled=len(pages), queued=len(queue))
                continue

            record = {
                "url": url,
                "final_url": final,
                "depth": depth,
                "status": status_val,
                "found_on": parent,
                "title": page_title,
                "content_type": ctype,
                "response_time_ms": resp_time_ms,
                "body_sample": html_body[:2000] if html_body else "",
                "internal_links": [],
                "external_links": [],
            }

            if 200 <= int(status_val) < 400 and is_html and same_site(final, base_domain, include_subdomains):
                extracted_title, internal_links, external_links = _extract_links_and_meta(
                    html_body, raw_final_url, depth, url, base_domain
                )
                if extracted_title:
                    record["title"] = extracted_title
                record["internal_links"] = internal_links
                record["external_links"] = external_links

            pages[url] = record
            if run_id:
                try:
                    db_record_page(run_id, record, db_path=db_path)
                except Exception:
                    pass

            print(f"[{len(pages)}] (depth {depth}, queued {len(queue)}, {resp_time_ms}ms) {status_val} {url}")
            emit(
                f"[{len(pages)}] {status_val} {url} ({resp_time_ms}ms)",
                stage="crawling",
                pages_crawled=len(pages),
                queued=len(queue),
                current_url=url,
                http_status=status_val,
            )
            if delay > 0:
                time.sleep(delay)
    finally:
        _close_pw()

    return pages, run_id


def save(pages, output_dir="."):
    os.makedirs(output_dir, exist_ok=True)
    sitemap_path = os.path.join(output_dir, "site_map.json")
    pages_csv_path = os.path.join(output_dir, "pages.csv")
    with open(sitemap_path, "w", encoding="utf-8") as f:
        json.dump(pages, f, indent=2, ensure_ascii=False)

    def write_pages_csv(f):
        w = csv.writer(f)
        w.writerow(["url", "depth", "status", "title", "found_on", "internal_link_count", "external_link_count"])
        for p in pages.values():
            w.writerow([
                p["url"], p["depth"], p["status"], p.get("title", ""), p.get("found_on", ""),
                len(p.get("internal_links", [])), len(p.get("external_links", [])),
            ])

    try:
        with open(pages_csv_path, "w", newline="", encoding="utf-8") as f:
            write_pages_csv(f)
    except PermissionError:
        fallback_csv = os.path.join(output_dir, "pages_latest.csv")
        print(f"[!] Warning: '{pages_csv_path}' is open in another program (e.g., Excel). Saving to '{fallback_csv}'.")
        with open(fallback_csv, "w", newline="", encoding="utf-8") as f:
            write_pages_csv(f)
    return sitemap_path, pages_csv_path


def parse_args():
    parser = argparse.ArgumentParser(
        description="Full-site crawler: scans homepage, follows every link recursively across the whole website."
    )
    parser.add_argument("url", help="Starting website URL (e.g. https://example.com or https://www.wikipedia.org)")
    parser.add_argument(
        "max_pages",
        nargs="?",
        type=int,
        default=DEFAULT_MAX_PAGES,
        help=f"Maximum pages to crawl (default: {DEFAULT_MAX_PAGES}, set 0 for unlimited)"
    )
    parser.add_argument(
        "--unlimited",
        action="store_true",
        help="Crawl the complete website without any page limit until every link is fetched."
    )
    parser.add_argument(
        "--exact-domain",
        action="store_true",
        help="Restrict crawling strictly to the exact host provided (ignore subdomains)."
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=DEFAULT_DELAY,
        help=f"Politeness delay between HTTP requests in seconds (default: {DEFAULT_DELAY})"
    )
    parser.add_argument(
        "--cookie",
        help="Raw cookie string for authentication (e.g. 'sessionid=abc123; user_id=456')"
    )
    parser.add_argument(
        "--cookies-file",
        help="Path to a JSON or Netscape cookies file exported from your browser"
    )
    parser.add_argument(
        "--header",
        action="append",
        dest="headers",
        help="Custom HTTP header in 'Key: Value' format (e.g. 'Authorization: Bearer <token>'). Can be specified multiple times."
    )
    parser.add_argument(
        "--login",
        action="store_true",
        help="Open an interactive browser window to log in once. Automatically captures and saves your session for all future runs."
    )
    parser.add_argument(
        "--browser-profile",
        default=".browser_profile",
        help="Path to persistent browser profile directory (default: .browser_profile)"
    )
    parser.add_argument(
        "--ignore-robots",
        action="store_true",
        help="Bypass robots.txt checks (essential for crawling logged-in pages like /auth, /profile, /dashboard)"
    )
    parser.add_argument(
        "--no-scan",
        action="store_true",
        help="Skip automatically running the WCAG compliance scan after crawling."
    )
    parser.add_argument(
        "--engine",
        choices=["both", "axe", "ibm"],
        default="both",
        help="Accessibility engine to run: 'both' (Deque axe-core + IBM Equal Access side by side), 'axe', or 'ibm' (default: both)"
    )
    parser.add_argument(
        "--db",
        default=DEFAULT_DB_PATH,
        help=f"Path to SQLite database (default: {DEFAULT_DB_PATH})"
    )
    parser.add_argument(
        "--export-csv",
        action="store_true",
        help="Export all audit results from database to downloadable CSV files."
    )
    return parser.parse_args()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Usage: python crawl_site.py https://yoursite.com [max_pages] [--unlimited] [--login] [--exact-domain] [--delay SECS] [--no-scan] [--db PATH] [--export-csv]")

    args = parse_args()

    if args.export_csv:
        db_export_to_csv(db_path=args.db)
        sys.exit(0)

    page_limit = None if args.unlimited or args.max_pages == 0 else args.max_pages
    include_sub = not args.exact_domain

    cookies_file = args.cookies_file
    ignore_robots = args.ignore_robots

    if args.login:
        saved_file = interactive_browser_login(
            start_url=args.url,
            profile_dir=args.browser_profile,
            save_cookies_file="cookies.json"
        )
        if saved_file:
            cookies_file = saved_file
            ignore_robots = True  # Authenticated crawling typically requires accessing /auth /profile
    elif not args.cookie and not cookies_file and os.path.exists("cookies.json"):
        cookies_file = "cookies.json"
        print("[*] Auto-detected existing 'cookies.json' from previous login. Automatically reusing session.")

    result, run_id = crawl(
        start_url=args.url,
        max_pages=page_limit,
        include_subdomains=include_sub,
        delay=args.delay,
        ignore_robots=ignore_robots,
        cookie=args.cookie,
        cookies_file=cookies_file,
        custom_headers=args.headers,
        db_path=args.db,
    )
    save(result)
    print(f"\nDone! Crawled {len(result)} pages. Saved to site_map.json and pages.csv")

    if not args.no_scan:
        print("\n" + "=" * 75)
        print(f" [>] AUTOMATICALLY STARTING WCAG COMPLIANCE SCAN (Mode: {args.engine.upper()})...")
        print("     Engines: Deque axe-core & IBM Equal Access Accessibility Checker")
        print("=" * 75 + "\n")
        try:
            from wcag_scan import run_scan
            run_scan(
                sitemap_path="site_map.json",
                run_id=run_id,
                db_path=args.db,
                cookie=args.cookie,
                cookies_file=cookies_file,
                engine=args.engine
            )
            # Export freshest CSVs from database
            db_export_to_csv(db_path=args.db, run_id=run_id)
        except Exception as e:
            print(f"[!] Error running WCAG accessibility scan: {e}")


