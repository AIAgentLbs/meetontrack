#!/bin/bash
# Every browser and UI-handler test, as CI runs them. Needs Node and the playwright package with its Chromium:
#   npm install -g playwright && npx playwright install chromium   (NODE_PATH="$(npm root -g)")
# A failing test gets one retry: some UI checks time out under CPU load. A retry that passes is still printed.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export NODE_PATH="${NODE_PATH:-$(npm root -g)}"
log="$(mktemp)"; failed=()
for test in "$ROOT"/scripts/test-*.cjs "$ROOT"/copilot/web/test_*_ui.cjs; do
  name="${test#"$ROOT"/}"
  if node "$test" >"$log" 2>&1; then echo "PASS $name"
  elif node "$test" >"$log" 2>&1; then echo "PASS $name (on retry: flaky)"
  else echo "FAIL $name"; tail -20 "$log"; failed+=("$name"); fi
done
rm -f "$log"
[ ${#failed[@]} -eq 0 ] || { echo "Failed: ${failed[*]}"; exit 1; }
