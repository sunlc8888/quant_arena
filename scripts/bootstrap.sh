#!/usr/bin/env bash
# Set up Quant Arena on a new machine.
#
# Usage: scripts/bootstrap.sh
#
# This script does three things:
#   1. It installs the locked environment into .venv with uv.
#   2. It creates arena.toml from arena.example.toml, if arena.toml is not there.
#   3. It makes sure that Python can import all the necessary libraries.

set -euo pipefail

cd "$(dirname "$0")/.."

if ! command -v uv >/dev/null 2>&1; then
    echo "ERROR: uv is not installed. Install uv first: https://docs.astral.sh/uv/" >&2
    exit 1
fi

# lightgbm and xgboost use the OpenMP runtime. On macOS, Homebrew supplies it.
if [[ "$(uname -s)" == "Darwin" ]]; then
    if ! { command -v brew >/dev/null 2>&1 && brew list libomp >/dev/null 2>&1; }; then
        echo "WARNING: libomp is not installed. If the import check fails, run: brew install libomp" >&2
    fi
fi

echo "==> Install the locked environment"
uv sync --locked

if [[ -f arena.toml ]]; then
    echo "==> arena.toml is already there. This script did not change it."
else
    cp arena.example.toml arena.toml
    echo "==> Created arena.toml. Edit the four roots if the defaults are not correct."
fi

echo "==> Check the imports"
uv run --locked python - <<'PY'
import importlib

# The engine, the libraries for the contestant models, the report, the leaderboard, and this package.
MODULES = [
    "nautilus_trader",
    "numpy",
    "pandas",
    "scipy",
    "sklearn",
    "statsmodels",
    "lightgbm",
    "xgboost",
    "polars",
    "pyarrow",
    "numba",
    "plotly",
    "streamlit",
    "arena",
]

failed = []
for name in MODULES:
    try:
        module = importlib.import_module(name)
    except Exception as exc:  # A missing system library gives OSError, not ImportError.
        failed.append(name)
        print(f"  FAIL  {name}: {exc}")
    else:
        print(f"  ok    {name} {getattr(module, '__version__', '')}")

if failed:
    raise SystemExit(f"ERROR: {len(failed)} import(s) failed: {', '.join(failed)}")
PY

echo "==> Done"
