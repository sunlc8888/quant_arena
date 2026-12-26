#!/usr/bin/env bash
# Build the report of the neutral challenge.
#
# Usage:
#   scripts/neutral_report/build.sh      -> reports/neutral_final_report.html
#   scripts/neutral_report/build.sh v2   -> reports/neutral_final_report_v2.html
#
# The build has three steps (four for v2):
#   1. make_neutral.py joins the parts into one script.
#   2. That script reads the results and writes the base page.
#   3. build_v3_neutral.py adds the CTA v3 format.
#   4. (v2 only) build_v2_polish.py adds v2 print, visual, and UX polish.
#
# The script reads the results of crypto_neutral_v1 and crypto_cta_v1. It does not
# change a file of the platform or a result.

set -euo pipefail

mode="${1:-v1}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
python="$repo/.venv/bin/python"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

"$python" "$here/make_neutral.py" "$work/build_neutral.py"
cd "$repo"
if ! "$python" "$work/build_neutral.py" crypto_neutral_v1 "$work/neutral_v2.html" "$here/summaries" > "$work/build.log" 2>&1; then
    tail -20 "$work/build.log"
    exit 1
fi
grep "^report" "$work/build.log"
if [[ "$mode" == "v2" ]]; then
    "$python" "$here/build_v3_neutral.py" "$work/neutral_v2.html" "$work/neutral_v3.html"
    "$python" "$here/build_v2_polish.py" "$work/neutral_v3.html" "$repo/reports/neutral_final_report_v2.html"
else
    "$python" "$here/build_v3_neutral.py" "$work/neutral_v2.html" "$repo/reports/neutral_final_report.html"
fi
