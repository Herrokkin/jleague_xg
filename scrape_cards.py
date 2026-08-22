"""
scrape_cards.py
===============
J.League 公式データサイト (data.j-league.or.jp/SFPR02/) から
2026 J1 のイエローカード・レッドカード・出場停止データを取得し
data/cards.csv に保存する。

Phase 2.2（出場停止リスク反映）の前提データ収集スクリプト。
手動または月次 cron での実行を想定。

実行例:
    ./venv/bin/python scrape_cards.py
    ./venv/bin/python scrape_cards.py --season 2026/27 --competition J1
"""

import argparse
import csv
import os
import sys
import unicodedata
from datetime import datetime
from playwright.sync_api import sync_playwright

CARDS_DATA_FILE = "data/cards.csv"
SFPR02_URL      = "https://data.j-league.or.jp/SFPR02/"

YELLOW_THRESHOLD_LINES = [4, 8, 12, 16]  # J1 累積警告による出場停止ライン


def normalize_text(text: str) -> str:
    return unicodedata.normalize("NFKC", text).strip()


def scrape_cards(season: str = "2026/27", competition: str = "J1") -> list[list[str]]:
    """
    SFPR02 から警告・退場・出場停止データを取得する。
    Returns: list of rows (each row is a list of strings from the table)
    """
    records: list[list[str]] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
            )
        )

        print(f"[CARDS] {SFPR02_URL} へアクセス...")
        try:
            page.goto(SFPR02_URL, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(3000)
        except Exception as e:
            print(f"[ERROR] ページアクセス失敗: {e}")
            browser.close()
            return []

        # シーズン選択
        _try_select(page, "season", season)
        # 大会選択
        _try_select(page, "competition", competition)

        # 検索ボタンをクリック
        _try_search(page)

        # テーブルからデータ取得
        records = _extract_table(page)
        print(f"[CARDS] {len(records)} 件取得")

        browser.close()

    return records


def _try_select(page, field_hint: str, value: str) -> None:
    """フィールド名ヒントでセレクトボックスを探して値をセットする。"""
    selectors = [
        f"select[name*='{field_hint}']",
        f"select#{field_hint}",
        f"select.{field_hint}",
    ]
    for sel in selectors:
        try:
            el = page.locator(sel)
            if el.count() > 0:
                el.first.select_option(label=value)
                page.wait_for_timeout(800)
                print(f"[CARDS] '{field_hint}' → '{value}' 選択")
                return
        except Exception:
            continue
    print(f"[WARN] '{field_hint}' セレクトボックス未検出（スキップ）")


def _try_search(page) -> None:
    """検索/送信ボタンをクリックする。"""
    selectors = [
        "input[type='submit']",
        "button[type='submit']",
        ".searchBtn",
        ".btnSearch",
        "button:has-text('検索')",
        "input[value='検索']",
    ]
    for sel in selectors:
        try:
            el = page.locator(sel)
            if el.count() > 0:
                el.first.click()
                page.wait_for_timeout(3000)
                print("[CARDS] 検索実行")
                return
        except Exception:
            continue
    print("[WARN] 検索ボタン未検出（ページ読み込みのみで続行）")


def _extract_table(page) -> list[list[str]]:
    """ページ内のデータテーブルから行を抽出する。"""
    rows_data: list[list[str]] = []
    selectors = [
        "table.dataTable tbody tr",
        "table.resultTable tbody tr",
        "table tbody tr",
        ".dataWrap tr",
    ]
    for sel in selectors:
        try:
            rows = page.locator(sel).all()
            if not rows:
                continue
            for row in rows:
                cells = row.locator("td").all()
                if not cells:
                    continue
                texts = []
                for c in cells:
                    try:
                        texts.append(normalize_text(c.inner_text(timeout=2000)))
                    except Exception:
                        texts.append("")
                if any(texts):
                    rows_data.append(texts)
            if rows_data:
                print(f"[CARDS] セレクタ '{sel}' でテーブル取得成功")
                return rows_data
        except Exception:
            continue
    print("[WARN] テーブルデータを取得できませんでした。SFPR02 のページ構造を確認してください。")
    return []


def save_cards(records: list[list[str]], season: str) -> None:
    """取得したカードデータを CSV に保存する（上書き）。"""
    os.makedirs(os.path.dirname(CARDS_DATA_FILE), exist_ok=True)
    retrieved = datetime.now().strftime("%Y/%m/%d")

    with open(CARDS_DATA_FILE, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["Season", "Team", "Player", "Yellow", "Red", "Suspension", "Retrieved"])
        for row in records:
            # 列数が不足する場合は空文字でパディング
            padded = (row + [""] * 6)[:6]
            writer.writerow([season] + padded + [retrieved])

    print(f"[CARDS] {len(records)} 件を {CARDS_DATA_FILE} に保存しました。")


def suspension_risk_summary() -> None:
    """
    data/cards.csv から次節出場停止リスク（累積警告ライン到達）のサマリーを出力する。
    Phase 2.2 実装前の手動確認用。
    """
    if not os.path.exists(CARDS_DATA_FILE):
        print("[WARN] data/cards.csv が存在しません。先に scrape_cards.py を実行してください。")
        return

    import csv as _csv
    risks = []
    with open(CARDS_DATA_FILE, encoding="utf-8-sig") as f:
        reader = _csv.DictReader(f)
        for row in reader:
            try:
                yellow = int(row.get("Yellow", 0) or 0)
            except ValueError:
                continue
            for line in YELLOW_THRESHOLD_LINES:
                if yellow >= line:
                    remaining = yellow - line
                    risks.append((row.get("Team", ""), row.get("Player", ""), yellow, line))
                    break

    if not risks:
        print("[INFO] 出場停止リスクのある選手はいません。")
        return

    print("\n=== 累積警告ライン到達（出場停止リスク） ===")
    for team, player, yellow, line in sorted(risks):
        print(f"  {team} / {player}: イエロー {yellow} 枚 (ライン {line})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="J.League カードデータ取得")
    parser.add_argument("--season",      default="2026/27", help="シーズン (例: 2026/27)")
    parser.add_argument("--competition", default="J1",      help="大会 (例: J1)")
    parser.add_argument("--summary",     action="store_true", help="出場停止リスクサマリーのみ表示")
    args = parser.parse_args()

    if args.summary:
        suspension_risk_summary()
        sys.exit(0)

    print(f"=== J.League カードデータ取得 (シーズン: {args.season}, 大会: {args.competition}) ===")
    records = scrape_cards(season=args.season, competition=args.competition)
    if records:
        save_cards(records, season=args.season.split("/")[0])
    else:
        print("[WARN] データを取得できませんでした。")
        print("       SFPR02 のページ構造を確認し、セレクタを調整してください。")
        sys.exit(1)
