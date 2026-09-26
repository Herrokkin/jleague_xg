import subprocess
import sys
import os
import logging
from logging.handlers import RotatingFileHandler

_PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
_DEFAULT_BROWSERS = os.path.join(_PROJECT_ROOT, ".playwright-browsers")
if os.path.isdir(_DEFAULT_BROWSERS):
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", _DEFAULT_BROWSERS)

import j_league_lib as lib

logger = logging.getLogger(__name__)


# J3: J.League公式サイトにxGデータが存在しない(2026-09-26確認、TD-014参照)ため、
# G/GAのみモデルを実装するまで日次パイプラインから一時除外する。
LEAGUES = ["j1", "j2"]


def main():
    lib.setup_logging()
    logger.info("=== J.League xG Analysis & Prediction Pipeline ===")

    python_bin = sys.executable
    all_failed_steps = []

    for league in LEAGUES:
        logger.info("### リーグ: %s ###", league.upper())

        # (command, cwd, label, requires_fresh_data)
        # requires_fresh_data=True のステップはスクレイピング(①)失敗時にスキップされる。
        # 古いデータでシートを上書きするのを防ぐ。
        steps = [
            ([python_bin, "scraper.py", "--league", league],               None, f"[{league}] ① 試合結果スクレイピング", False),
            ([python_bin, "evaluate_predictions.py", "--league", league],  None, f"[{league}] ② 前回予測の RPS 評価",   False),
            ([python_bin, "scraper.py", "--upcoming", "--league", league], None, f"[{league}] ③ 次節対戦カード取得",     False),
            ([python_bin, "predict_standings.py", "--league", league],     None, f"[{league}] ④ シーズン順位予測",       True),
            ([python_bin, "predict_match_probs.py", "--league", league],   None, f"[{league}] ⑤ 試合スコア確率予測",     True),
        ]

        # scrape_ok はリーグ単位で独立管理する(1リーグの失敗が他リーグをブロックしない)
        scrape_ok = True

        for command, cwd, label, requires_fresh_data in steps:
            # ① が失敗していたら古いデータでシートを上書きしない
            if requires_fresh_data and not scrape_ok:
                logger.warning("スクレイピング失敗のため '%s' をスキップ (旧データでの上書きを防止)", label)
                all_failed_steps.append(f"{label} [スキップ]")
                continue

            logger.info(">> %s", label)
            success = _run_command(command, cwd)

            if not success:
                all_failed_steps.append(label)
                if "①" in label:
                    scrape_ok = False
                    logger.warning("データ取得失敗 → [%s] ④⑤をスキップします", league)
                else:
                    logger.warning("ステップ '%s' 失敗。次のステップを続行します。", label)

    logger.info("=== Pipeline Finished ===")
    if all_failed_steps:
        logger.error("失敗・スキップしたステップ: %s", ", ".join(all_failed_steps))
        sys.exit(1)
    else:
        logger.info("全ステップ正常完了")


def _run_command(command, cwd=None):
    """プロジェクトルートを基準にコマンドを実行する。"""
    project_root = os.path.dirname(os.path.abspath(__file__))
    abs_cwd      = os.path.join(project_root, cwd) if cwd else project_root
    logger.debug("Executing: %s  (cwd=%s)", " ".join(command), abs_cwd)
    try:
        subprocess.run(command, check=True, text=True, cwd=abs_cwd, env=os.environ)
        return True
    except subprocess.CalledProcessError as e:
        logger.error("Command failed (exit %d): %s", e.returncode, " ".join(command))
        return False
    except FileNotFoundError as e:
        logger.error("Executable not found: %s", e)
        return False


if __name__ == "__main__":
    main()
