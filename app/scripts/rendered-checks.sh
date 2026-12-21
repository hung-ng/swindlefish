#!/usr/bin/env bash
# Deterministic rendered verification for plan 034.
#
# cmux's WKWebView has no viewport emulation. Each state is therefore loaded in
# an iframe pinned to the target size, so innerWidth, innerHeight, 100dvh, and
# media queries all see the intended viewport. The `renderFixture` route exists
# only in Vite development builds and never fetches an account or starts WASM.
set -euo pipefail

URL="${1:-http://127.0.0.1:5173}"
STATES=(incomplete unlock moments detail scratch promotion failed game-long game-empty)

SURFACE=$(cmux --json browser open "$URL" | sed -n 's/.*"surface_ref" : "\([^"]*\)".*/\1/p')
printf 'surface: %s\n' "$SURFACE"
cmux browser "$SURFACE" get url >/dev/null
cmux browser "$SURFACE" wait --load-state complete --timeout-ms 20000 >/dev/null

check_state() {
  local width="$1" height="$2" state="$3" result
  result=$(cmux browser "$SURFACE" eval "
    (() => {
      const existing = document.getElementById('rc-frame');
      if (existing) existing.remove();
      const frame = document.createElement('iframe');
      frame.id = 'rc-frame';
      frame.style.cssText = 'position:fixed;top:0;left:0;width:${width}px;height:${height}px;border:0;z-index:99999';
      const fixtureUrl = new URL('${URL}');
      fixtureUrl.searchParams.set('renderFixture', '${state}');
      frame.src = fixtureUrl.href;
      document.body.appendChild(frame);

      const waitFor = (test, timeoutMs = 5000) => new Promise((resolve) => {
        const started = Date.now();
        const tick = () => {
          const found = test();
          if (found) return resolve(found);
          if (Date.now() - started > timeoutMs) return resolve(null);
          setTimeout(tick, 40);
        };
        tick();
      });

      const drive = async (w, d) => {
        const clickTab = (name) => [...d.querySelectorAll('[role=tab]')]
          .find((candidate) => candidate.textContent.trim() === name)?.click();
        const playMove = async (from, to) => {
          const board = d.querySelector('cg-board');
          if (!board) return false;
          const rect = board.getBoundingClientRect();
          const center = (square) => {
            const file = square.charCodeAt(0) - 97;
            const rank = Number(square[1]) - 1;
            return {
              x: rect.left + ((file + 0.5) * rect.width) / 8,
              y: rect.top + ((7 - rank + 0.5) * rect.height) / 8,
            };
          };
          const clickSquare = (square) => {
            const point = center(square);
            const target = d.elementFromPoint(point.x, point.y) ?? board;
            target.dispatchEvent(new w.MouseEvent('mousedown', {
              bubbles: true,
              cancelable: true,
              button: 0,
              buttons: 1,
              clientX: point.x,
              clientY: point.y,
            }));
            d.dispatchEvent(new w.MouseEvent('mouseup', {
              bubbles: true,
              cancelable: true,
              button: 0,
              buttons: 0,
              clientX: point.x,
              clientY: point.y,
            }));
          };
          clickSquare(from);
          await new Promise((resolve) => setTimeout(resolve, 30));
          clickSquare(to);
          await new Promise((resolve) => setTimeout(resolve, 140));
          return true;
        };

        if ('${state}' === 'incomplete') {
          const firstMove = d.querySelector('.move-cell-button');
          firstMove?.click();
          d.dispatchEvent(new w.KeyboardEvent('keydown', {
            key: 'ArrowRight',
            bubbles: true,
            cancelable: true,
          }));
          await new Promise((resolve) => setTimeout(resolve, 50));
        } else if ('${state}' === 'unlock') {
          d.querySelector('[data-render-unlock]')?.click();
          await waitFor(() => (
            d.querySelector('.analysis-lock-note') === null &&
            d.querySelector('.board')?.getAttribute('tabindex') === '0'
          ));
          clickTab('Moves');
          await playMove('d2', 'd4');
          await waitFor(() => d.querySelector('.scratch-move-cell .move-cell-button'));
        } else if ('${state}' === 'detail') {
          const banner = d.createElement('div');
          banner.textContent = 'Private review';
          banner.style.padding = '4px';
          d.body.prepend(banner);
          clickTab('Moves');
          (await waitFor(() => d.querySelector('[data-game-ply=\"3\"]')))?.click();
          (await waitFor(() => d.querySelector('.insight-why')))?.click();
          await waitFor(() => d.querySelector('.insight-popover'));
        } else if ('${state}' === 'scratch') {
          clickTab('Moves');
          for (const [from, to] of [
            ['d2', 'd4'],
            ['d7', 'd5'],
            ['c2', 'c4'],
            ['e7', 'e6'],
          ]) await playMove(from, to);
          await waitFor(() => d.querySelectorAll('.scratch-move-cell .move-cell-button').length === 4);
          const scratchBody = d.querySelector('.scratch-move-table tbody');
          const originalRows = [...scratchBody.children];
          const moveScroll = d.querySelector('.move-table-scroll');
          let copyCount = 0;
          while (moveScroll.scrollHeight <= moveScroll.clientHeight && copyCount < 20) {
            for (const original of originalRows) {
              const copy = original.cloneNode(true);
              copy.classList.add('rendered-overflow-copy');
              copy.setAttribute('aria-hidden', 'true');
              for (const button of copy.querySelectorAll('button')) button.tabIndex = -1;
              scratchBody.appendChild(copy);
              copyCount += 1;
            }
          }
          d.querySelector('.review-rail').scrollIntoView({ block: 'start' });
          moveScroll.scrollTop = moveScroll.scrollHeight;
          await new Promise((resolve) => setTimeout(resolve, 50));
        } else if ('${state}' === 'promotion') {
          await playMove('a7', 'a8');
          await waitFor(() => d.querySelector('.promotion-chooser'));
        } else if ('${state}' === 'failed') {
          clickTab('Moves');
          await playMove('d2', 'd4');
          await waitFor(() => d.querySelector('.scratch-retry'));
        } else if ('${state}' === 'game-long' || '${state}' === 'game-empty') {
          clickTab('Game');
          await new Promise((resolve) => setTimeout(resolve, 50));
        }
      };

      return new Promise((resolve) => {
        frame.onload = () => setTimeout(async () => {
          const w = frame.contentWindow;
          const d = frame.contentDocument;
          await waitFor(() => d.querySelector('.review-workspace'));
          await drive(w, d);

          const root = d.documentElement;
          const q = (selector) => d.querySelector(selector);
          const rectFitsWidth = (element) => {
            if (!element) return false;
            const rect = element.getBoundingClientRect();
            return rect.width > 0 && rect.left >= -1 && rect.right <= w.innerWidth + 1;
          };
          const board = q('.board-pane');
          const rail = q('.review-rail');
          const panel = q('.rail-panel');
          const moveScroller = q('.move-table-scroll');
          const scratchScore = q('.scratch-score');
          const scratchStyle = scratchScore ? w.getComputedStyle(scratchScore) : null;
          const scratchReturnDock = q('.scratch-return-dock');
          const scratchReturnRect = scratchReturnDock?.getBoundingClientRect();
          const transportButtons = [...d.querySelectorAll('.transport-button')];
          const previousButton = transportButtons.find((button) =>
            button.getAttribute('aria-label')?.startsWith('Previous move')
          );
          const nextButton = transportButtons.find((button) =>
            button.getAttribute('aria-label')?.startsWith('Next move')
          );
          const focusRulePresent = [...d.styleSheets].some((sheet) =>
            [...(sheet.cssRules ?? [])].some((rule) =>
              /:focus-visible/.test(rule.selectorText ?? '') &&
              /outline:\s*2px/.test(rule.style?.cssText ?? '')
            )
          );

          const detail = q('.insight-popover');
          const detailRect = detail?.getBoundingClientRect();
          const stateChecks = {
            detail:
              detail?.tabIndex === 0 &&
              detailRect.height > 0 &&
              detailRect.bottom <= panel.getBoundingClientRect().bottom + 1 &&
              detailRect.top >= q('.insight-why').getBoundingClientRect().bottom &&
              detail.scrollHeight > detail.clientHeight &&
              w.getComputedStyle(detail).overflowY === 'auto' &&
              (w.innerWidth < 800 || root.scrollHeight <= w.innerHeight + 1),
            incomplete:
              q('.toolbar-progress') !== null &&
              d.querySelectorAll('.move-table-scroll .move-table tbody tr').length === 10 &&
              d.querySelectorAll('.move-table-scroll .is-pending').length > 0 &&
              [...d.querySelectorAll('.move-cell-button')]
                .every((button) => button.disabled) &&
              transportButtons.every((button) => button.disabled) &&
              q('.move-cell-button[aria-current=true]') === null &&
              /Move review unlocks/.test(q('.analysis-lock-note')?.textContent ?? '') &&
              q('.board')?.getAttribute('tabindex') === null &&
              q('.board')?.getAttribute('aria-keyshortcuts') === null,
            unlock:
              q('.analysis-lock-note') === null &&
              q('.board')?.getAttribute('tabindex') === '0' &&
              d.querySelectorAll('.scratch-move-cell .move-cell-button').length === 1,
            moments:
              d.querySelectorAll('.moments-list > li').length === 5 &&
              q('.moments-list .is-great') !== null &&
              q('.moments-list .is-blunder') !== null,
            scratch:
              d.querySelectorAll('.scratch-move-table tbody tr:not(.rendered-overflow-copy) .scratch-move-cell .move-cell-button').length === 4 &&
              d.querySelectorAll('.scratch-move-table tbody tr:not(.rendered-overflow-copy)').length === 2 &&
              /Exploration from game start/.test(q('.scratch-score-header')?.textContent ?? '') &&
              q('.scratch-score-header button') === null &&
              q('.move-table-scroll > .move-table > tbody > .scratch-inline-row:first-child') !== null &&
              scratchStyle !== null &&
              scratchStyle.borderRightStyle !== 'none' &&
              Number.parseFloat(scratchStyle.borderRightWidth) > 0 &&
              scratchReturnDock !== null &&
              /Return to game/.test(scratchReturnDock.textContent ?? '') &&
              scratchReturnRect.top >= -1 &&
              scratchReturnRect.bottom <= w.innerHeight + 1 &&
              (w.innerWidth >= 800 || moveScroller.scrollHeight > moveScroller.clientHeight) &&
              (moveScroller.scrollHeight <= moveScroller.clientHeight || moveScroller.scrollTop > 0) &&
              q('.notable-navigator') === null &&
              previousButton?.disabled === false &&
              nextButton?.disabled === true &&
              q('#analysis-move-entry') === null &&
              q('.variation-tree') === null,
            promotion:
              q('[role=dialog].promotion-chooser') !== null &&
              d.querySelectorAll('.promotion-options button').length === 4,
            failed:
              q('.scratch-retry') !== null &&
              /Retry analysis/.test(q('.scratch-retry')?.textContent ?? ''),
            'game-long':
              /What the clock changed/.test(q('.game-clock')?.textContent ?? '') &&
              [...d.querySelectorAll('.player-name')]
                .every((node) => (
                  rectFitsWidth(node) && w.getComputedStyle(node).textOverflow === 'ellipsis'
                )),
            'game-empty':
              /No major turning points/.test(q('.game-moments')?.textContent ?? '') &&
              /starting time was not published/.test(q('.game-clock')?.textContent ?? ''),
          };

          const markers = [...d.querySelectorAll('.game-arc-marker')];
          const plot = q('.game-arc-plot')?.getBoundingClientRect();
          const graphMarkersInside = !plot || markers.every((marker) => {
            const rect = marker.getBoundingClientRect();
            const x = rect.left + rect.width / 2;
            const y = rect.top + rect.height / 2;
            return x >= plot.left - 1 && x <= plot.right + 1 && y >= plot.top - 1 && y <= plot.bottom + 1;
          });
          const checks = {
            viewportMatches: w.innerWidth === ${width} && w.innerHeight === ${height},
            noHorizontalPageScroll: root.scrollWidth <= root.clientWidth + 1,
            boardFitsWidth: rectFitsWidth(board),
            railFitsWidth: rectFitsWidth(rail),
            railDoesNotOverflow: panel !== null && panel.scrollWidth <= panel.clientWidth + 1,
            focusRulePresent,
            graphMarkersInside,
            state: stateChecks['${state}'],
          };
          resolve(JSON.stringify({
            fixture: '${state}',
            viewport: [w.innerWidth, w.innerHeight],
            passed: Object.values(checks).every(Boolean),
            checks,
          }));
        }, 150);
      });
    })()
  ")
  printf '%s\n' "$result"
  if ! printf '%s' "$result" | rg -q '"passed":true'; then
    printf 'rendered check failed: %s at %sx%s\n' "$state" "$width" "$height" >&2
    exit 1
  fi
}

for viewport in "1280 720" "1440 900" "820 1180" "390 844"; do
  read -r width height <<<"$viewport"
  printf '%s\n' "--- ${width}x${height} ---"
  for state in "${STATES[@]}"; do
    check_state "$width" "$height" "$state"
  done
done

cmux browser "$SURFACE" eval "document.getElementById('rc-frame')?.remove(); 'cleaned'" >/dev/null
printf '%s\n' "--- done ---"
