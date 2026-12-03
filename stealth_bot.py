#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
stealth_bot.py — stealthový prohlížeč/crawler pro testování anti-bot ochrany.

Postaveno na patchright (patchovaný Playwright) + reálný nainstalovaný Chrome.
Používej POUZE na vlastní weby nebo tam, kde máš povolení.

Režimy:
  probe  <url?>   Ověří "neviditelnost" — vypíše signály, které čtou anti-bot systémy.
  visit  <url>    Načte jednu stránku, uloží screenshot/HTML/cookies/localStorage.
  crawl  <url>    Projde web (BFS), ukládá artefakty a JSON report.
  drive  <url?>   Interaktivní ovládání (REPL) — ovládáš prohlížeč ručně.

Společné volby:
  --headed            viditelný prohlížeč (výchozí)
  --headless          nový headless (skrytější než starý)
  --proxy URL         proxy např. http://127.0.0.1:8080
  --user-agent UA     přepsat User-Agent
  --locale L          locale, výchozí cs-CZ
  --timezone TZ       výchozí Europe/Prague
  --out DIR           výstupní adresář
  --slow-mo MS        zpomalení akcí (pro viditelné ladění)
"""
import argparse
import json
import random
import re
import sys
import time
from collections import deque
from pathlib import Path
from urllib.parse import urljoin, urlparse

try:
    from patchright.sync_api import sync_playwright
except ImportError as e:  # pragma: no cover
    sys.exit(
        "patchright není nainstalovaný.\n"
        "Spusť:  .venv/bin/pip install patchright\n"
        f"({e})"
    )


# --------------------------------------------------------------------------- #
#  Stealth launch & context
# --------------------------------------------------------------------------- #

STEALTH_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-infobars",
    "--disable-dev-shm-usage",
]


def launch(playwright, args):
    """Spustí reálný Chrome s patchright (stealth je zapnutý automaticky)."""
    launch_kwargs = dict(
        channel="chrome",            # reálný nainstalovaný Chrome
        headless=args.headless,
        slow_mo=args.slow_mo or 0,
        args=STEALTH_ARGS,
    )
    if args.proxy:
        launch_kwargs["proxy"] = {"server": args.proxy}
    return playwright.chromium.launch(**launch_kwargs)


def build_clean_ua(browser):
    """Čistý UA bez 'HeadlessChrome' — verze odvozená z reálného Chrome."""
    try:
        version = browser.version or "156"
        major = version.split(".")[0]
    except Exception:
        major = "156"
    # Chrome na macOS (Intel i Apple Silicon) reportuje Intel token.
    return (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        f"Chrome/{major}.0.0.0 Safari/537.36"
    )


def new_context(browser, args):
    """Vytvoří stealth kontext s realistickými hodnotami."""
    ctx_kwargs = dict(
        locale=args.locale,
        timezone_id=args.timezone,
        viewport={"width": args.width, "height": args.height},
        device_scale_factor=1,
        is_mobile=False,
        has_touch=False,
        color_scheme="light",
        # realistický jazyk
        extra_http_headers={
            "Accept-Language": f"{args.locale},{args.locale[:2]};q=0.9,en;q=0.8",
        },
    )
    # Vždy čistý UA (v headless režimu Chrome hlásí 'HeadlessChrome', což prozrazuje).
    ctx_kwargs["user_agent"] = args.user_agent or build_clean_ua(browser)
    return browser.new_context(**ctx_kwargs)


# --------------------------------------------------------------------------- #
#  Human-like pomocníci
# --------------------------------------------------------------------------- #

def human_pause(min_ms=250, max_ms=1200):
    time.sleep(random.uniform(min_ms, max_ms) / 1000)


def human_scroll(page):
    """Projede stránku jako člověk (scrolly + pohyby myší)."""
    try:
        height = page.evaluate("document.body.scrollHeight")
        y = 0
        while y < height:
            delta = random.randint(200, 600)
            y += delta
            page.mouse.wheel(0, delta)
            human_pause(150, 500)
        # trochu zpět a zastavit
        page.mouse.wheel(0, -random.randint(200, 400))
        human_pause(200, 600)
    except Exception:
        pass


# --------------------------------------------------------------------------- #
#  Fingerprint probe
# --------------------------------------------------------------------------- #

PROBE_JS = """
() => {
  const out = {};
  out.userAgent = navigator.userAgent;
  out.webdriver = navigator.webdriver;
  out.languages = navigator.languages;
  out.language = navigator.language;
  out.platform = navigator.platform;
  out.plugins = Array.from(navigator.plugins || []).map(p => p.name);
  out.mimeTypes = navigator.mimeTypes ? navigator.mimeTypes.length : -1;
  out.hardwareConcurrency = navigator.hardwareConcurrency;
  out.deviceMemory = navigator.deviceMemory || null;
  out.maxTouchPoints = navigator.maxTouchPoints;
  out.vendor = navigator.vendor;
  out.productSub = navigator.productSub;
  out.doNotTrack = navigator.doNotTrack;
  out.cookieEnabled = navigator.cookieEnabled;
  out.userAgentData = navigator.userAgentData ? {
    brands: navigator.userAgentData.brands,
    mobile: navigator.userAgentData.mobile,
    platform: navigator.userAgentData.platform,
  } : null;

  out.screen = { w: screen.width, h: screen.height, availW: screen.availWidth, availH: screen.availHeight, colorDepth: screen.colorDepth, pixelDepth: screen.pixelDepth };
  out.window = { outerW: window.outerWidth, outerH: window.outerHeight, innerW: window.innerWidth, innerH: window.innerHeight };
  out.timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  out.timezoneOffset = new Date().getTimezoneOffset();
  out.visibilityState = document.visibilityState;

  // chrome runtime / plugins leak
  out.hasChrome = !!(window.chrome);
  out.hasChromeRuntime = !!(window.chrome && window.chrome.runtime);
  out.hasChromeLoadTimes = !!(window.chrome && window.chrome.loadTimes);
  out.hasChromeCsi = !!(window.chrome && window.chrome.csi);
  out.chromeKeys = window.chrome ? Object.keys(window.chrome) : [];

  // permissions (často čte bot-detekce)
  try {
    out.permissionsQuery = (() => {
      const p = navigator.permissions;
      return typeof (p && p.query) === "function";
    })();
  } catch (e) { out.permissionsQuery = false; }

  // WebGL — odhalí headless/virtuální GPU
  try {
    const gl = document.createElement("canvas").getContext("webgl");
    if (gl) {
      const dbg = gl.getExtension("WEBGL_debug_renderer_info");
      out.webgl = {
        vendor: dbg ? gl.getParameter(dbg.UNMASKED_VENDOR_WEBGL) : gl.getParameter(gl.VENDOR),
        renderer: dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
        version: gl.getParameter(gl.VERSION),
        shadingLanguageVersion: gl.getParameter(gl.SHADING_LANGUAGE_VERSION),
      };
    } else { out.webgl = null; }
  } catch (e) { out.webgl = "error:" + e.message; }

  // canvas fingerprint (jednoduchý hash)
  try {
    const c = document.createElement("canvas");
    c.width = 220; c.height = 30;
    const x = c.getContext("2d");
    x.textBaseline = "top";
    x.font = "14px 'Arial'";
    x.fillStyle = "#f60"; x.fillRect(0,0,220,30);
    x.fillStyle = "#069"; x.fillText("stealth probe 123", 4, 6);
    out.canvasHash = c.toDataURL().length;
  } catch (e) { out.canvasHash = "error"; }

  out.connection = navigator.connection ? { effectiveType: navigator.connection.effectiveType, rtt: navigator.connection.rtt } : null;
  return out;
}
"""


def probe(page):
    data = page.evaluate(PROBE_JS)
    checks = [
        ("navigator.webdriver == false", data.get("webdriver") is False, data.get("webdriver")),
        ("UA bez 'HeadlessChrome'", "HeadlessChrome" not in str(data.get("userAgent")), data.get("userAgent")),
        ("má pluginy (Chrome >= 4)", len(data.get("plugins", [])) >= 4, len(data.get("plugins", []))),
        ("má MIME typy", (data.get("mimeTypes") or 0) >= 1, data.get("mimeTypes")),
        ("languages vyplněné", bool(data.get("languages")), data.get("languages")),
        ("platform == MacIntel", data.get("platform") == "MacIntel", data.get("platform")),
        ("window.chrome existuje", data.get("hasChrome") is True, data.get("hasChrome")),
        ("userAgentData (Client Hints)", data.get("userAgentData") is not None, data.get("userAgentData")),
        ("WebGL renderer != SwiftShader", "SwiftShader" not in str(data.get("webgl", {})), data.get("webgl")),
        ("permissions.query funguje", data.get("permissionsQuery") is True, data.get("permissionsQuery")),
        ("timezone == Europe/Prague", data.get("timezone") == "Europe/Prague", data.get("timezone")),
    ]
    print("\n=== FINGERPRINT PROBE ===")
    for label, ok, val in checks:
        mark = "✔" if ok else "✘ POZOR"
        print(f"  {mark}  {label}   ->  {val!r}")
    print("\n=== RAW ===")
    print(json.dumps(data, indent=2, ensure_ascii=False, default=str))
    return data


# --------------------------------------------------------------------------- #
#  Ukládání artefaktů
# --------------------------------------------------------------------------- #

def save_artifacts(page, outdir: Path, name: str, args):
    outdir.mkdir(parents=True, exist_ok=True)
    shot = outdir / f"{name}.png"
    html = outdir / f"{name}.html"
    try:
        page.screenshot(path=str(shot), full_page=True)
    except Exception as e:
        print(f"  ! screenshot selhal: {e}")
    try:
        html.write_text(page.content(), encoding="utf-8")
    except Exception as e:
        print(f"  ! html selhal: {e}")
    cookies = page.context.cookies()
    storage = {}
    try:
        storage = page.evaluate(
            "() => {const o={}; for (const k of Object.keys(localStorage)) o[k]=localStorage.getItem(k); return o;}"
        )
    except Exception:
        pass
    meta = {
        "url": page.url,
        "title": page.title(),
        "cookies": cookies,
        "localStorage": storage,
    }
    (outdir / f"{name}.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )
    print(f"  uloženo: {shot.name}, {html.name}, {name}.json")


# --------------------------------------------------------------------------- #
#  Režimy
# --------------------------------------------------------------------------- #

def cmd_probe(playwright, args):
    browser = launch(playwright, args)
    ctx = new_context(browser, args)
    page = ctx.new_page()
    url = args.url or "https://bot.sannysoft.com/"
    print(f"Probe -> {url}")
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(3000)
    probe(page)
    if args.out:
        save_artifacts(page, Path(args.out), "probe", args)
    browser.close()


def cmd_visit(playwright, args):
    browser = launch(playwright, args)
    ctx = new_context(browser, args)
    page = ctx.new_page()
    print(f"Visit -> {args.url}")
    resp = page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(2500)
    human_scroll(page)
    status = resp.status if resp else None
    print(f"  status: {status}  final URL: {page.url}")
    print(f"  title: {page.title()}")
    if args.probe_after:
        probe(page)
    if args.out:
        save_artifacts(page, Path(args.out), "visit", args)
    browser.close()


def cmd_crawl(playwright, args):
    browser = launch(playwright, args)
    ctx = new_context(browser, args)
    page = ctx.new_page()

    start = urlparse(args.url)
    base_origin = f"{start.scheme}://{start.netloc}"
    queue = deque([(args.url, 0)])
    visited = set()
    report = {"start": args.url, "pages": []}
    outdir = Path(args.out) if args.out else None
    if outdir:
        outdir.mkdir(parents=True, exist_ok=True)

    print(f"Crawl -> {args.url}  (max_pages={args.max_pages}, max_depth={args.max_depth}, same-host={args.same_host})")
    idx = 0
    while queue and idx < args.max_pages:
        url, depth = queue.popleft()
        if url in visited:
            continue
        if depth > args.max_depth:
            continue
        visited.add(url)
        idx += 1
        print(f"\n[{idx}/{args.max_pages}] ({depth}) {url}")
        try:
            resp = page.goto(url, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(1800)
            status = resp.status if resp else None
        except Exception as e:
            print(f"  ! chyba: {e}")
            report["pages"].append({"url": url, "depth": depth, "error": str(e)})
            continue

        final_url = page.url
        title = page.title()
        print(f"  status={status} final={final_url} title={title[:60]!r}")
        if args.scroll:
            human_scroll(page)

        if outdir:
            slug = re.sub(r"[^A-Za-z0-9_-]+", "_", urlparse(final_url).path.strip("/")) or "index"
            save_artifacts(page, outdir, f"{idx:03d}_{slug[:60]}", args)

        # sběr odkazů
        links = []
        if args.same_host:
            try:
                raw = page.evaluate(
                    "() => Array.from(document.querySelectorAll('a[href]')).map(a => a.href)"
                )
                for href in raw:
                    p = urlparse(href)
                    target = f"{p.scheme}://{p.netloc}"
                    if p.scheme in ("http", "https") and target == base_origin:
                        links.append(href)
            except Exception:
                pass
        else:
            links = []

        report["pages"].append({
            "index": idx, "url": url, "depth": depth, "status": status,
            "final_url": final_url, "title": title,
            "links_found": len(links), "links": links,
        })

        for link in links:
            if link not in visited:
                queue.append((link, depth + 1))

        human_pause(args.min_delay, args.max_delay)

    if outdir:
        (outdir / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(f"\nReport -> {outdir/'report.json'}")
    print(f"\nHotovo: prošlo {len(visited)} unikátních URL.")
    browser.close()


def cmd_drive(playwright, args):
    """Interaktivní ovládání prohlížeče (REPL)."""
    browser = launch(playwright, args)
    ctx = new_context(browser, args)
    page = ctx.new_page()
    if args.url:
        print(f"Otevírám {args.url}")
        page.goto(args.url, wait_until="domcontentloaded", timeout=60000)

    print("\nOvládání (piš příkazy, nápověda: help):")
    print("  goto <url> | click <selector> | fill <sel> <text> | dump | screenshot [file]")
    print("  html [file] | cookies | back | forward | reload | url | title | wait <ms> | quit\n")

    outdir = Path(args.out) if args.out else Path(".")
    while True:
        try:
            line = input("bot> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not line:
            continue
        parts = line.split(maxsplit=2)
        cmd = parts[0].lower()
        try:
            if cmd == "quit" or cmd == "exit":
                break
            elif cmd == "help":
                print("goto|click|fill|dump|screenshot|html|cookies|back|forward|reload|url|title|wait|quit")
            elif cmd == "goto" and len(parts) > 1:
                page.goto(parts[1], wait_until="domcontentloaded", timeout=60000)
                print("  ->", page.url)
            elif cmd == "click" and len(parts) > 1:
                page.click(parts[1], timeout=15000)
                print("  clicked")
            elif cmd == "fill" and len(parts) > 2:
                page.fill(parts[1], parts[2])
                print("  filled")
            elif cmd == "dump":
                probe(page)
            elif cmd == "screenshot":
                f = parts[1] if len(parts) > 1 else str(outdir / "shot.png")
                page.screenshot(path=f, full_page=True)
                print("  ->", f)
            elif cmd == "html":
                f = parts[1] if len(parts) > 1 else str(outdir / "page.html")
                Path(f).write_text(page.content(), encoding="utf-8")
                print("  ->", f)
            elif cmd == "cookies":
                print(json.dumps(page.context.cookies(), indent=2, ensure_ascii=False, default=str))
            elif cmd == "back":
                page.go_back()
            elif cmd == "forward":
                page.go_forward()
            elif cmd == "reload":
                page.reload()
            elif cmd == "url":
                print(page.url)
            elif cmd == "title":
                print(page.title())
            elif cmd == "wait" and len(parts) > 1:
                page.wait_for_timeout(int(parts[1]))
            else:
                print("  neznámý příkaz")
        except Exception as e:
            print(f"  ! {e}")
    browser.close()


# --------------------------------------------------------------------------- #
#  CLI
# --------------------------------------------------------------------------- #

def main():
    ap = argparse.ArgumentParser(description="Stealth bot (patchright + reálný Chrome).")
    sub = ap.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--headed", dest="headless", action="store_false", default=False)
    common.add_argument("--headless", dest="headless", action="store_true")
    common.add_argument("--proxy")
    common.add_argument("--user-agent")
    common.add_argument("--locale", default="cs-CZ")
    common.add_argument("--timezone", default="Europe/Prague")
    common.add_argument("--width", type=int, default=1366)
    common.add_argument("--height", type=int, default=768)
    common.add_argument("--slow-mo", type=int, default=0)
    common.add_argument("--out", default="out")

    p_probe = sub.add_parser("probe", parents=[common], help="ověř stealth (fingerprint)")
    p_probe.add_argument("url", nargs="?")

    p_visit = sub.add_parser("visit", parents=[common], help="načti jednu stránku")
    p_visit.add_argument("url")
    p_visit.add_argument("--probe-after", action="store_true", help="po načtení spustit fingerprint probe")

    p_crawl = sub.add_parser("crawl", parents=[common], help="projdi web (BFS)")
    p_crawl.add_argument("url")
    p_crawl.add_argument("--max-pages", type=int, default=50)
    p_crawl.add_argument("--max-depth", type=int, default=3)
    p_crawl.add_argument("--same-host", action=argparse.BooleanOptionalAction, default=True, help="jen stejný host (výchozí)")
    p_crawl.add_argument("--min-delay", type=int, default=800)
    p_crawl.add_argument("--max-delay", type=int, default=2500)
    p_crawl.add_argument("--scroll", action=argparse.BooleanOptionalAction, default=True, help="lidský scroll (výchozí)")

    p_drive = sub.add_parser("drive", parents=[common], help="interaktivní ovládání")
    p_drive.add_argument("url", nargs="?")

    args = ap.parse_args()
    with sync_playwright() as pw:
        if args.command == "probe":
            cmd_probe(pw, args)
        elif args.command == "visit":
            cmd_visit(pw, args)
        elif args.command == "crawl":
            cmd_crawl(pw, args)
        elif args.command == "drive":
            cmd_drive(pw, args)


if __name__ == "__main__":
    main()
