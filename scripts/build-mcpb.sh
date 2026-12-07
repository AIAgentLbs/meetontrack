#!/usr/bin/env bash
# Build meetontrack.mcpb for the Official MCP Registry (MEETONTRACK-233): mcp/manifest.json plus the
# stdlib-only copilot/web/mcp_server.py, zipped. Prints the SHA-256 that mcp/server.json must carry.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
out="$(realpath -m "${1:-$root/dist/meetontrack.mcpb}")"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/server" "$(dirname "$out")"
cp "$root/mcp/manifest.json" "$tmp/"
cp "$root/copilot/web/mcp_server.py" "$tmp/server/"
cp "$root/LICENSE" "$tmp/" 2>/dev/null || true
rm -f "$out"
(cd "$tmp" && TZ=UTC touch -t 202601010000 manifest.json server server/mcp_server.py LICENSE 2>/dev/null; zip -X -q -r "$out" .)
sha256sum "$out" | cut -d' ' -f1
