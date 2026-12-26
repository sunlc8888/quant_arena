#!/usr/bin/env bash
# Build the combined champion report: reports/quant_arena_champion_report.html
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
"$repo/.venv/bin/python" "$here/build_combined.py"
