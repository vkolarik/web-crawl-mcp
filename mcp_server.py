#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
web-crawl — stealth MCP server pro ovládání prohlížeče.

Nástroje odpovídají standardnímu Playwright MCP (`browser_*`), ale běží na
patchright + reálném Chrome (stealth). MCP název: "web-crawl".

Spuštění (stdio):
    python mcp_server.py [--headed] [--proxy URL] [--browser chrome|chromium|auto]
"""
import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

from patchright.async_api import async_playwright

from stealth_bot import PROBE_JS, STEALTH_ARGS


def _build_server():
    """Vytvoří MCP server: MCPServer (mcp 2.x) nebo FastMCP (mcp 1.x)."""
    try:
        from mcp.server.mcpserver import MCPServer, Image
        return MCPServer(
            name="web-crawl",
            title="Web Crawl — stealth browser",
            description=(
                "Stealth browser control (real Chrome via patchright). "
                "Navigate, snapshot (accessibility tree with refs), click, type, screenshot, "
                "crawl, fingerprint probe. For testing anti-bot protection on your own sites."
            ),
            version="1.0.0",
        ), Image
    except ImportError:
        from mcp.server.fastmcp import FastMCP, Image
        return FastMCP("web-crawl"), Image


mcp, Image = _build_server()


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def _clean_ua(browser):
    try:
        major = (browser.version or "158").split(".")[0]
    except Exception:
        major = "158"
    if sys.platform == "darwin":
        plat = "Macintosh; Intel Mac OS X 10_15_7"
    elif sys.platform.startswith("linux"):
        plat = "X11; Linux x86_64"
    else:
        plat = "Windows NT 10.0; Win64; x64"
    return (
        f"Mozilla/5.0 ({plat}) AppleWebKit/537.36 "
        f"(KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"
    )


class Session:
    def __init__(self, opts):
        self.opts = opts
        self._pw = None
        self._browser = None
        self._ctx = None
        self._index = 0
        self._lock = asyncio.Lock()
        self.console = []
        self.requests = []
        self.dialogs = []

    # ---- lifecycle ------------------------------------------------------
    async def ensure(self):
        async with self._lock:
            if self._browser is not None:
                return
            self._pw = await async_playwright().start()
            self._browser = await self._launch(self._pw)
            ctx_kwargs = dict(
                locale=self.opts.locale,
                timezone_id=self.opts.timezone,
                viewport={"width": self.opts.width, "height": self.opts.height},
                user_agent=self.opts.user_agent or _clean_ua(self._browser),
                color_scheme="light",
                device_scale_factor=1,
            )
            self._ctx = await self._browser.new_context(**ctx_kwargs)
            page = await self._ctx.new_page()
            self._attach(page)
            self._index = 0

    async def _launch(self, pw):
        kw = dict(
            headless=self.opts.headless,
            args=STEALTH_ARGS,
            chromium_sandbox=not getattr(self.opts, "no_sandbox", False),
        )
        if getattr(self.opts, "executable", None):
            return await pw.chromium.launch(executable_path=self.opts.executable, **kw)
        chan = (self.opts.browser or "auto").lower()
        if chan == "chrome":
            return await pw.chromium.launch(channel="chrome", **kw)
        if chan == "chromium":
            return await pw.chromium.launch(**kw)
        # auto: zkus systémový Chrome, jinak bundled Chromium
        try:
            return await pw.chromium.launch(channel="chrome", **kw)
        except Exception:
            log("[web-crawl] systémový Chrome nenalezen, zkouším bundled Chromium")
            return await pw.chromium.launch(**kw)

    def _attach(self, page):
        page.on("console", lambda m: self.console.append({"type": m.type, "text": m.text}))
        page.on(
            "request",
            lambda r: self.requests.append({"method": r.method, "url": r.url,
                                            "type": r.resource_type}),
        )

        async def _on_dialog(d):
            self.dialogs.append({"type": d.type, "message": d.message})
            try:
                await d.dismiss()
            except Exception:
                pass

        page.on("dialog", lambda d: asyncio.ensure_future(_on_dialog(d)))

    async def page(self):
        await self.ensure()
        pages = self._ctx.pages
        if not pages:
            p = await self._ctx.new_page()
            self._attach(p)
            pages = self._ctx.pages
        if self._index >= len(pages):
            self._index = len(pages) - 1
        return pages[self._index]

    async def close(self):
        try:
            if self._browser:
                await self._browser.close()
        except Exception:
            pass
        try:
            if self._pw:
                await self._pw.stop()
        except Exception:
            pass
        self._pw = self._browser = self._ctx = None

    async def snapshot(self):
        page = await self.page()
        try:
            return await page.aria_snapshot(mode="ai")
        except Exception as e:
            return f"(snapshot selhal: {e})"


session: Session = None  # nastaví main()


# ---------------------------------------------------------------------------
#  Nástroje (browser_* = standard Playwright MCP)
# ---------------------------------------------------------------------------

@mcp.tool()
async def browser_navigate(url: str) -> str:
    """Přejde na URL a vrátí titulek + accessibility snapshot (s refy pro browser_click)."""
    page = await session.page()
    resp = await page.goto(url, wait_until="domcontentloaded", timeout=60000)
    await page.wait_for_timeout(2000)
    title = await page.title()
    snap = await session.snapshot()
    status = resp.status if resp else "?"
    return f"Navigated to {page.url} (status {status}, title: {title!r})\n\n{snap[:30000]}"


@mcp.tool()
async def browser_navigate_back() -> str:
    """Jdi zpět v historii prohlížeče."""
    page = await session.page()
    await page.go_back()
    await page.wait_for_timeout(1000)
    return f"Back -> {page.url}\n\n{ (await session.snapshot())[:30000] }"


@mcp.tool()
async def browser_snapshot() -> str:
    """Vrátí accessibility snapshot aktuální stránky s refy ([ref=eN])."""
    return (await session.snapshot())[:30000]


async def _resolve(ref=None, element=None):
    page = await session.page()
    if ref:
        return page.get_by_ref(ref)
    if element:
        candidates = [
            lambda: page.get_by_role("button", name=element),
            lambda: page.get_by_role("link", name=element),
            lambda: page.get_by_text(element, exact=False),
            lambda: page.get_by_label(element, exact=False),
            lambda: page.get_by_placeholder(element, exact=False),
        ]
        for c in candidates:
            try:
                loc = c()
                if await loc.count():
                    return loc.first
            except Exception:
                pass
    raise ValueError("Zadej 'ref' (z browser_snapshot) nebo 'element' (popis/text).")


@mcp.tool()
async def browser_click(ref: str | None = None, element: str | None = None) -> str:
    """Klikni na element. Použij 'ref' ze snapshotu (např. e12) nebo 'element' (text/popisek)."""
    loc = await _resolve(ref, element)
    await loc.click(timeout=15000)
    await (await session.page()).wait_for_timeout(800)
    return f"Clicked. URL: {(await session.page()).url}"


@mcp.tool()
async def browser_double_click(ref: str | None = None, element: str | None = None) -> str:
    """Dvojklik na element (ref nebo element)."""
    loc = await _resolve(ref, element)
    await loc.dblclick(timeout=15000)
    return "Double-clicked."


@mcp.tool()
async def browser_type(
    ref: str | None = None,
    element: str | None = None,
    text: str = "",
    submit: bool = False,
) -> str:
    """Napiš text do pole (ref/element). submit=True odešle Enterem."""
    loc = await _resolve(ref, element)
    await loc.fill("")
    await loc.type(text, delay=40)
    if submit:
        await loc.press("Enter")
        await (await session.page()).wait_for_timeout(1500)
    return f"Typed {len(text)} chars" + (" and pressed Enter." if submit else ".")


@mcp.tool()
async def browser_fill(ref: str | None = None, element: str | None = None, value: str = "") -> str:
    """Nastav hodnotu pole přímo (fill)."""
    loc = await _resolve(ref, element)
    await loc.fill(value)
    return f"Filled with {len(value)} chars."


@mcp.tool()
async def browser_select_option(
    ref: str | None = None,
    element: str | None = None,
    values: list[str] | None = None,
) -> str:
    """Vyber možnost(i) v <select> podle value/label."""
    loc = await _resolve(ref, element)
    vals = values or []
    picked = await loc.select_option(vals)
    return f"Selected: {picked}"


@mcp.tool()
async def browser_hover(ref: str | None = None, element: str | None = None) -> str:
    """Najeď myší na element."""
    loc = await _resolve(ref, element)
    await loc.hover(timeout=15000)
    return "Hovered."


@mcp.tool()
async def browser_press_key(key: str) -> str:
    """Stiskni klávesu (např. 'Enter', 'Escape', 'Control+A')."""
    page = await session.page()
    await page.keyboard.press(key)
    return f"Pressed {key}."


@mcp.tool()
async def browser_take_screenshot(filename: str | None = None, full_page: bool = True) -> Image:
    """Ulož screenshot (nebo vrať obrázek). filename = cesta k .png."""
    page = await session.page()
    data = await page.screenshot(full_page=full_page, type="png")
    if filename:
        p = Path(filename)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return Image(path=str(p))
    return Image(data=data, format="png")


@mcp.tool()
async def browser_wait_for(time: float | None = None, text: str | None = None) -> str:
    """Počkej (sekundy) a/nebo na výskyt textu."""
    page = await session.page()
    if text:
        await page.get_by_text(text, exact=False).first.wait_for(timeout=int((time or 15) * 1000))
        return f"Text found: {text!r}"
    if time:
        await page.wait_for_timeout(int(time * 1000))
        return f"Waited {time}s."
    return "Nothing to wait for."


@mcp.tool()
async def browser_evaluate(expression: str) -> str:
    """Spusť JavaScript v kontextu stránky a vrať výsledek."""
    page = await session.page()
    result = await page.evaluate(expression)
    try:
        return json.dumps(result, ensure_ascii=False, default=str)[:20000]
    except Exception:
        return str(result)[:20000]


@mcp.tool()
async def browser_tabs(action: str = "list", index: int | None = None) -> str:
    """Správa tabů: list | create | select | close."""
    await session.ensure()
    pages = session._ctx.pages
    act = (action or "list").lower()
    if act == "create":
        p = await session._ctx.new_page()
        session._attach(p)
        session._index = len(pages) - 1
        return f"Created tab {session._index}."
    if act == "select":
        if index is None or not (0 <= index < len(pages)):
            return f"Neplatný index. Taby: {len(pages)}."
        session._index = index
        return f"Selected tab {index}: {pages[index].url}"
    if act == "close":
        if index is None:
            index = session._index
        if 0 <= index < len(pages):
            await pages[index].close()
            session._index = max(0, min(session._index, len(session._ctx.pages) - 1))
            return f"Closed tab {index}."
        return "Neplatný index."
    lines = []
    for i, p in enumerate(pages):
        try:
            t = await p.title()
        except Exception:
            t = "?"
        lines.append(f"[{i}]{' *' if i == session._index else ''} {p.url} | {t[:50]}")
    return "\n".join(lines) or "Žádné taby."


@mcp.tool()
async def browser_console_messages() -> str:
    """Vrátí zachycené konzolové zprávy."""
    if not session.console:
        return "Žádné konzolové zprávy."
    return "\n".join(f"[{m['type']}] {m['text']}" for m in session.console[-200:])


@mcp.tool()
async def browser_network_requests() -> str:
    """Vrátí zachycené síťové requesty (method + URL)."""
    if not session.requests:
        return "Žádné requesty."
    return "\n".join(
        f"{r['method']} {r['url']}" for r in session.requests[-200:]
    )


@mcp.tool()
async def browser_handle_dialog(accept: bool = True, prompt_text: str | None = None) -> str:
    """Dialogy se automaticky zavírají (dismiss). Vrátí, co bylo zachyceno."""
    if not session.dialogs:
        return "Žádný dialog."
    last = session.dialogs[-1]
    return f"Poslední dialog: {last['type']} — {last['message']!r} (auto-dismiss)"


@mcp.tool()
async def browser_resize(width: int, height: int) -> str:
    """Změň velikost viewportu."""
    page = await session.page()
    await page.set_viewport_size({"width": width, "height": height})
    return f"Viewport {width}x{height}."


@mcp.tool()
async def browser_file_upload(
    ref: str | None = None,
    element: str | None = None,
    files: list[str] | None = None,
) -> str:
    """Nahraj soubor(y) do <input type=file>."""
    loc = await _resolve(ref, element)
    await loc.set_input_files(files or [])
    return f"Uploaded {len(files or [])} file(s)."


@mcp.tool()
async def browser_close() -> str:
    """Zavři prohlížeč a uvolni prostředky."""
    await session.close()
    return "Browser closed."


@mcp.tool()
async def browser_probe() -> str:
    """Zobraz fingerprint/signály, které čtou anti-bot systémy (webdriver, UA, WebGL…)."""
    page = await session.page()
    return json.dumps(await page.evaluate(PROBE_JS), indent=2, ensure_ascii=False, default=str)


@mcp.tool()
async def browser_crawl(url: str, max_pages: int = 30, max_depth: int = 2) -> str:
    """Projdi web (BFS) a vrať JSON report (URL, status, titulek, odkazy)."""
    from urllib.parse import urlparse
    from collections import deque

    page = await session.page()
    start = urlparse(url)
    origin = f"{start.scheme}://{start.netloc}"
    queue = deque([(url, 0)])
    seen, report = set(), []
    while queue and len(report) < max_pages:
        u, d = queue.popleft()
        if u in seen or d > max_depth:
            continue
        seen.add(u)
        try:
            resp = await page.goto(u, wait_until="domcontentloaded", timeout=45000)
            await page.wait_for_timeout(1200)
            status = resp.status if resp else None
            links = await page.evaluate(
                "() => Array.from(document.querySelectorAll('a[href]')).map(a=>a.href)"
            )
        except Exception as e:
            report.append({"url": u, "depth": d, "error": str(e)})
            continue
        keep = []
        for href in links:
            p = urlparse(href)
            if p.scheme in ("http", "https") and f"{p.scheme}://{p.netloc}" == origin:
                keep.append(href)
                if href not in seen:
                    queue.append((href, d + 1))
        report.append({"url": u, "depth": d, "status": status, "title": await page.title(),
                       "links": keep[:200]})
        await page.wait_for_timeout(600)
    return json.dumps({"start": url, "pages": report}, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------

def main():
    global session
    ap = argparse.ArgumentParser(description="web-crawl MCP server (stealth).")
    ap.add_argument("--headless", dest="headless", action="store_true", default=True)
    ap.add_argument("--headed", dest="headless", action="store_false")
    ap.add_argument("--proxy")
    ap.add_argument("--user-agent")
    ap.add_argument("--locale", default="cs-CZ")
    ap.add_argument("--timezone", default="Europe/Prague")
    ap.add_argument("--width", type=int, default=1366)
    ap.add_argument("--height", type=int, default=900)
    ap.add_argument("--browser", default="auto", choices=["auto", "chrome", "chromium"])
    ap.add_argument("--executable", help="Přímá cesta k prohlížeči (např. Nix Chromium).")
    ap.add_argument("--no-sandbox", action="store_true", help="Vypne sandbox (nutné na NixOS).")
    args = ap.parse_args()

    session = Session(args)
    log(f"[web-crawl] start (browser={args.browser}, headless={args.headless})")
    mcp.run()  # stdio


if __name__ == "__main__":
    main()
