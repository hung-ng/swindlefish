#!/usr/bin/env bash
# Rendered verification for plan 018 §11.
#
# cmux's WKWebView exposes no viewport emulation, so each target viewport is
# measured inside an iframe pinned to that exact size: the document inside sees
# the real innerWidth/innerHeight, so 100dvh and every media query resolve as
# they would in a browser window of that size.
#
# The app has no URL routing: the workspace is reached only by fetching an
# account and picking a game. The iframe below loads the app fresh, so it lands
# on the picker and has to be driven from there — which is what `USERNAME` is
# for. Without it only the entry screen is measured, and every workspace check
# reports false.
#
#   app/scripts/rendered-checks.sh <url> [username]
set -euo pipefail

URL="${1:?usage: rendered-checks.sh <url> [username]}"
USERNAME="${2:-}"

SURFACE=$(cmux --json browser open "$URL" | sed -n 's/.*"surface_ref" : "\([^"]*\)".*/\1/p')
echo "surface: $SURFACE"
cmux browser "$SURFACE" wait --load-state complete --timeout-ms 20000 >/dev/null

check_viewport() {
  local width="$1" height="$2"
  echo "--- ${width}x${height} ---"
  cmux browser "$SURFACE" eval "
    (() => {
      const existing = document.getElementById('rc-frame');
      if (existing) existing.remove();
      const f = document.createElement('iframe');
      f.id = 'rc-frame';
      f.style.cssText = 'position:fixed;top:0;left:0;width:${width}px;height:${height}px;border:0;z-index:99999';
      f.src = location.href;
      document.body.appendChild(f);

      // React tracks its own value on inputs, so setting .value directly is not
      // seen. Set through the native setter, then dispatch the event React binds.
      const setInputValue = (input, value) => {
        const setter = Object.getOwnPropertyDescriptor(
          window.HTMLInputElement.prototype, 'value',
        ).set;
        setter.call(input, value);
        input.dispatchEvent(new Event('input', { bubbles: true }));
      };

      // Drive the fresh app to a reviewed game: fetch the account, pick the
      // first game, and wait for the workspace to mount.
      const reachWorkspace = async (d) => {
        const username = ${USERNAME:+\"$USERNAME\"};
        if (!username) return;
        const input = d.querySelector('#username');
        if (!input) return;
        setInputValue(input, username);
        [...d.querySelectorAll('button')]
          .find((b) => /fetch games/i.test(b.textContent))?.click();
        const firstGame = await waitFor(d, '.game-picker button', 20000);
        firstGame?.click();
        await waitFor(d, '.review-workspace', 20000);
        // Let the seeded grades and the board settle before measuring.
        await new Promise((r) => setTimeout(r, 1500));
      };

      const waitFor = (d, selector, timeoutMs) => new Promise((resolve) => {
        const started = Date.now();
        const tick = () => {
          const found = d.querySelector(selector);
          if (found) return resolve(found);
          if (Date.now() - started > timeoutMs) return resolve(null);
          setTimeout(tick, 100);
        };
        tick();
      });

      return new Promise((resolve) => {
        f.onload = () => setTimeout(async () => {
          const w = f.contentWindow, d = f.contentDocument;
          await reachWorkspace(d);
          const root = d.documentElement;
          const q = (sel) => d.querySelector(sel);
          const visible = (el) => {
            if (!el) return false;
            const r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0 && r.bottom <= ${height} + 1;
          };
          const table = q('.move-table-scroll');
          const transport = q('.transport');
          const strips = [...d.querySelectorAll('.player-strip')];
          const lowerStrip = strips[strips.length - 1];
          const transportGap = transport && lowerStrip
            ? transport.getBoundingClientRect().top - lowerStrip.getBoundingClientRect().bottom
            : null;
          resolve(JSON.stringify({
            viewport: [w.innerWidth, w.innerHeight],
            pageDoesNotScroll: root.scrollHeight <= root.clientHeight + 1,
            pageDoesNotScrollHorizontally: root.scrollWidth <= root.clientWidth + 1,
            boardVisible: visible(q('.board-pane')),
            transportVisible: visible(transport),
            transportAttachedToBoard: transportGap !== null && transportGap <= 140,
            bothStrips: d.querySelectorAll('.player-strip').length === 2,
            evaluationVisible: visible(q('.evaluation-rail')),
            moveTableScrollsInternally:
              table !== null && table.scrollHeight > table.clientHeight + 1,
            tabs: d.querySelectorAll('[role=tab]').length,
          }));
        }, 400);
      });
    })()
  "
}

check_viewport 1280 720
check_viewport 1440 900
# The responsive fallback: board and transport stay together, targets stay usable.
check_viewport 820 1180
check_viewport 390 844

cmux browser "$SURFACE" eval "document.getElementById('rc-frame')?.remove(); 'cleaned'" >/dev/null
echo "--- done ---"
