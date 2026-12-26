#!/usr/bin/env bash
# Build the report of the neutral challenge: reports/neutral_final_report_v2.html
#
# Usage:
#   scripts/neutral_report/build.sh            -> reports/neutral_final_report_v2.html
#   scripts/neutral_report/build.sh <output>   -> the output file that you give
#
# The build has four steps:
#   1. make_neutral.py joins the parts into one script.
#   2. That script reads the results and writes the base page and its KPI file.
#   3. build_v3_neutral.py adds the format of the CTA report, version 3.
#   4. build_v2_polish.py adds the print styles and the last format changes.
#
# The script reads the results of crypto_neutral_v1 and crypto_cta_v1. It does not
# change a file of the platform or a result.

set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
output="${1:-$repo/reports/neutral_final_report_v2.html}"
python="$repo/.venv/bin/python"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

"$python" "$here/make_neutral.py" "$work/build_neutral.py"
cd "$repo"
if ! "$python" "$work/build_neutral.py" crypto_neutral_v1 "$work/neutral_base.html" "$here/summaries" > "$work/build.log" 2>&1; then
    tail -20 "$work/build.log"
    exit 1
fi
grep "^report" "$work/build.log"
"$python" "$here/build_v3_neutral.py" "$work/neutral_base.html" "$work/neutral_v3.html"
"$python" "$here/build_v2_polish.py" "$work/neutral_v3.html" "$output"
