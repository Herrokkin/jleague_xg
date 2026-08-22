"""
bulk_scrape.py
==============
指定した期間の試合結果を一括スクレイピングする。
シーズン開始後に過去分をまとめて取り込むときや、
スクレイピングが失敗した日付のリランに使用する。

使用例:
    # デフォルト期間 (スクリプト内の start/end_date) で実行
    ./venv/bin/python bulk_scrape.py

    # 期間を指定して実行
    ./venv/bin/python bulk_scrape.py 2026/04/01 2026/04/11
"""

import subprocess
import sys
from datetime import datetime, timedelta


DEFAULT_START = "2026/04/01"
DEFAULT_END   = (datetime.now() - timedelta(days=1)).strftime("%Y/%m/%d")


def run_bulk(start_date_str: str, end_date_str: str) -> None:
    """start_date_str から end_date_str の期間を 1 日ずつスクレイピングする。"""
    start_date = datetime.strptime(start_date_str, "%Y/%m/%d")
    end_date   = datetime.strptime(end_date_str,   "%Y/%m/%d")

    curr = start_date
    while curr <= end_date:
        date_str = curr.strftime("%Y/%m/%d")
        print(f"\n{'=' * 42}")
        print(f"  Scraping: {date_str}")
        print(f"{'=' * 42}")
        subprocess.run([sys.executable, "scraper.py", date_str], check=False)
        curr += timedelta(days=1)

    print("\n[INFO] 一括スクレイピング完了。")


if __name__ == "__main__":
    args  = sys.argv[1:]
    start = args[0] if len(args) > 0 else DEFAULT_START
    end   = args[1] if len(args) > 1 else DEFAULT_END
    print(f"[INFO] 期間: {start} → {end}")
    run_bulk(start, end)
