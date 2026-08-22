#!/usr/bin/env bash
set -euo pipefail

# Directory of this script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

# Ensure homebrew tools (gws, python) are in PATH
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:${PATH}"

# Set Playwright browsers path to local project directory
export PLAYWRIGHT_BROWSERS_PATH="${SCRIPT_DIR}/.playwright-browsers"

# Execute pipeline with venv python
exec "${SCRIPT_DIR}/venv/bin/python" run_pipeline.py >> "${SCRIPT_DIR}/pipeline.log" 2>&1
