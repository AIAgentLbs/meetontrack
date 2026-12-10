"""Every screen at several window sizes: is anything cut off that the user cannot scroll to (MEETONTRACK-249)?

Opens the running app (default http://127.0.0.1:43121) in headless Chromium, switches views on the page only
(Home, Past calls, a past call, After, Call; nothing is sent or changed on the server), scrolls every
scrollable panel and lists visible text, buttons and fields that never come into view. Optional --css-from
serves styles.css and screens.css from a working copy while the data comes from the running app.

    uv run --with playwright python scripts/check_layout.py [--url URL] [--css-from copilot/web] [--shots DIR]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SIZES = [(1440, 900), (1280, 760), (1100, 560), (960, 600), (800, 560), (700, 520)]
TARGETS = ("button, a[href], input, textarea, select, h1, h2, h3, h4, p, li, .archive-item, .board-item, "
           ".fact-body, summary")

# Elements that never come into view while each scrollable panel is scrolled from top to bottom.
PROBE = """async ([scope, selector]) => {
  const visible = el => { const cs = getComputedStyle(el), r = el.getBoundingClientRect();
    return r.width > 2 && r.height > 2 && cs.visibility !== 'hidden' && cs.display !== 'none' && !el.closest('[hidden], .visually-hidden, details:not([open]) > :not(summary)'); };
  const label = el => (el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + ' "' + (el.innerText || el.value || el.placeholder || el.getAttribute('aria-label') || '').trim().slice(0, 40).replace(/\\s+/g, ' ') + '"');
  const root = document.querySelector(scope); if (!root) return ['missing ' + scope];
  const all = [...root.querySelectorAll(selector)].filter(visible).filter(el => !el.closest('.topbar .menu'));
  const seen = new Set();
  // In view: inside the window and inside every ancestor that clips (overflow other than visible), by at least 8 px.
  const shown = el => { let r = el.getBoundingClientRect(); let top = Math.max(0, r.top), bottom = Math.min(innerHeight, r.bottom),
      left = Math.max(0, r.left), right = Math.min(innerWidth, r.right);
    for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) { const cs = getComputedStyle(a);
      if (cs.overflowY === 'visible' && cs.overflowX === 'visible') continue; const c = a.getBoundingClientRect();
      top = Math.max(top, c.top); bottom = Math.min(bottom, c.top + a.clientHeight); left = Math.max(left, c.left); right = Math.min(right, c.left + a.clientWidth); }
    return bottom - top >= Math.min(8, r.height - 1) && right - left >= Math.min(8, r.width - 1); };
  const look = () => { for (const el of all) if (!seen.has(el) && shown(el)) seen.add(el); };
  const frame = () => new Promise(r => requestAnimationFrame(() => r()));
  // The page itself scrolls when the body lets it (overflow propagates from body to the window).
  const scrollable = el => el === document.scrollingElement
    ? !/(hidden|clip)/.test(getComputedStyle(document.body).overflowY) && el.scrollHeight > el.clientHeight + 2
    : /(auto|scroll)/.test(getComputedStyle(el).overflowY) && el.scrollHeight > el.clientHeight + 2;
  const panels = [document.scrollingElement, ...root.querySelectorAll('*'), ...(root.parentElement ? [root] : [])].filter(el => el && scrollable(el) && (el === document.scrollingElement || visible(el)));
  look();
  for (const panel of panels) {
    const start = panel.scrollTop, outer = [];
    // A panel inside another scrolling panel (the journal inside a call) is first scrolled to, as the user would.
    for (let a = panel.parentElement; a; a = a.parentElement) if (scrollable(a)) {
      outer.push([a, a.scrollTop]);
      a.scrollTop += panel.getBoundingClientRect().top - (a === document.scrollingElement ? 0 : a.getBoundingClientRect().top); }
    for (let top = 0; top <= panel.scrollHeight; top += Math.max(40, panel.clientHeight * 0.6)) { panel.scrollTop = top; await frame(); look(); }
    panel.scrollTop = panel.scrollHeight; await frame(); look();
    panel.scrollTop = start; for (const [a, top] of outer) a.scrollTop = top; await frame();
  }
  return all.filter(el => !seen.has(el)).map(label);
}"""

SCOPES = {"home": "#home", "past": "#archive-dialog", "past-call": "#archive-dialog", "after": "#after", "board": ".workspace", "call": "#call"}
VIEWS = {
    "home": "window.localStorage.removeItem('meetontrack-view'); openView('home')",
    "after": "openView('after')",
    "board": "openView('after'); openCallPanel('board')",
    "call": "openCallPanel(null); openView('call')",
}


def main() -> int:
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:43121/")
    parser.add_argument("--css-from", type=Path, help="serve styles.css and screens.css from this folder")
    parser.add_argument("--shots", type=Path, help="save a screenshot of each view and size here")
    parser.add_argument("--browser", default="", help="Chromium or Chrome executable (default: Playwright's)")
    parser.add_argument("--sizes", default="", help="only these, e.g. 960x600,800x560")
    parser.add_argument("--wait", type=float, default=8.0, help="seconds for the app's data to load")
    args = parser.parse_args()
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
    problems = 0
    with sync_playwright() as playwright:
        sizes = [tuple(map(int, item.split("x"))) for item in args.sizes.split(",") if item] or SIZES
        for width, height in sizes:  # a fresh browser per size: one tab over a big archive grows heavy
            browser = playwright.chromium.launch(args=["--disable-dev-shm-usage"],
                                                **({"executable_path": args.browser} if args.browser else {}))
            page = browser.new_page(viewport={"width": width, "height": height}, locale="ru-RU")
            page.add_init_script("localStorage.setItem('meetontrack-started', '1')")
            if args.css_from:
                for name in ("styles.css", "screens.css"):
                    body = (args.css_from / name).read_text(encoding="utf-8")
                    page.route(f"**/{name}*", lambda route, *_, body=body: route.fulfill(body=body, content_type="text/css"))
            page.goto(args.url, wait_until="domcontentloaded", timeout=90000)
            page.wait_for_timeout(args.wait * 1000)
            steps = [(name, script) for name, script in VIEWS.items()]
            steps.insert(1, ("past", "document.getElementById('archive-button').click()"))
            steps.insert(2, ("past-call", "document.querySelector('.archive-item')?.click()"))
            for name, script in steps:
                try:
                    page.evaluate(f"() => {{ {script}; }}")
                    if name == "past":
                        page.wait_for_function("() => document.querySelector('.archive-item')", timeout=60000)
                    page.wait_for_timeout(2500 if name.startswith("past") else 1200)
                    if args.shots:
                        page.screenshot(path=str(args.shots / f"{name}-{width}x{height}.png"))
                    lost = page.evaluate(PROBE, [SCOPES[name], TARGETS])
                except Exception as error:  # a crashed tab is reported, the other sizes still run
                    print(json.dumps({"view": name, "size": f"{width}x{height}", "error": str(error)[:120]}))
                    problems += 1
                    break
                problems += bool(lost)
                print(json.dumps({"view": name, "size": f"{width}x{height}", "unreachable": len(lost),
                                  "examples": lost[:6]}, ensure_ascii=False))
                if name == "past-call":
                    page.evaluate("() => document.getElementById('archive-button').click()")  # close Past calls
                    page.wait_for_timeout(500)
            browser.close()
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
