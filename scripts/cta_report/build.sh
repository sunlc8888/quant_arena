#!/usr/bin/env bash
# Build the report of the CTA challenge: reports/cta_final_report_v3.html
#
# Usage:
#   scripts/cta_report/build.sh            -> reports/cta_final_report_v3.html
#   scripts/cta_report/build.sh <output>   -> the output file that you give
#
# The build has three steps:
#   1. make_cta.py joins the parts into one script.
#   2. That script reads the results and writes the base page and the facts of the page.
#   3. build_v3.py adds the format of version 3.
#
# The script reads the results of crypto_cta_v1. It does not change a file of the
# platform or a result.

set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
output="${1:-$repo/reports/cta_final_report_v3.html}"
python="$repo/.venv/bin/python"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

"$python" "$here/make_cta.py" "$work/build_cta.py"
cd "$repo"
if ! "$python" "$work/build_cta.py" crypto_cta_v1 "$work/cta_base.html" "$here/summaries" > "$work/build.log" 2>&1; then
    tail -20 "$work/build.log"
    exit 1
fi
grep "^report" "$work/build.log"
"$python" "$here/build_v3.py" "$work/cta_base.html" "$output"
