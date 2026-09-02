#!/usr/bin/env bash
set -euo pipefail

# Directory of this script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

# Ensure homebrew tools (gws, python) are in PATH
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:${PATH}"

# Set Playwright browsers path to local project directory
export PLAYWRIGHT_BROWSERS_PATH="${SCRIPT_DIR}/.playwright-browsers"

# cron実行時はmacOSのログインKeychainにアクセスできず、gwsのkeyring暗号化認証情報が
# 読み書きできない(失敗時に破損/消失する)。Keychain非依存のプレーン認証情報ファイルを
# 明示指定することで、対話セッション外でも認証が安定して機能するようにする。
export GOOGLE_WORKSPACE_CLI_CREDENTIALS_FILE="${HOME}/.config/gws/cron_credentials.json"

# Execute pipeline with venv python
exec "${SCRIPT_DIR}/venv/bin/python" run_pipeline.py >> "${SCRIPT_DIR}/pipeline.log" 2>&1
