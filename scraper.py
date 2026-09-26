import json
import sys
import re
import time
import unicodedata
import subprocess
import os
import logging
import pandas as pd
from datetime import datetime, timedelta
from functools import wraps

_DEFAULT_BROWSERS = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".playwright-browsers")
if os.path.isdir(_DEFAULT_BROWSERS):
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", _DEFAULT_BROWSERS)

from playwright.sync_api import sync_playwright

import j_league_lib as lib

DATA_FILE  = 'data/results.csv'  # j_league_lib.DATA_FILE と同じ値
STATS_FILE = 'data/stats.csv'   # 説明変数 (Shots/Corners/Fouls) — 目的変数と分離

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# ユーティリティ
# ---------------------------------------------------------------------------

def load_config(config_path="config.json", league="j1"):
    """
    SPREADSHEET_ID 環境変数で spreadsheet_id を上書き可能。
    "leagues" キーを持つ新フォーマットの場合は指定リーグの設定を展開する
    (j_league_lib.load_config と同じロジック。後方互換のため両ファイルに実装を保持)。
    """
    with open(config_path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    if "leagues" in raw:
        if league not in raw["leagues"]:
            raise ValueError(f"Unknown league '{league}' in {config_path}")
        config = dict(raw["leagues"][league])
        config["spreadsheet_id"] = raw.get("spreadsheet_id")
    else:
        config = raw

    spreadsheet_id = os.environ.get("SPREADSHEET_ID")
    if spreadsheet_id:
        config["spreadsheet_id"] = spreadsheet_id
    return config

def get_sheet_name(config, key):
    """★ 改善 3-3: 新旧両フォーマットに対応したシート名取得"""
    if "sheets" in config:
        return config["sheets"].get(key, key)
    if key == "results":
        return config.get("sheet_name", "2026-27_Result")
    return key

def get_mapped_team(team_name, mapping):
    """略称 → 正式チーム名 (マッピング未定義の場合はそのまま返す)"""
    return mapping.get(team_name.strip(), team_name.strip())

def normalize_text(text):
    """全角英数字・記号を半角に変換する (例: ２．１７ → 2.17)"""
    return unicodedata.normalize("NFKC", text)

# ---------------------------------------------------------------------------
# ★ 改善 2-3: リトライデコレータ
# ---------------------------------------------------------------------------

def with_retry(max_retries=3, delay=5):
    """
    ネットワーク処理などを自動リトライするデコレータ。
    失敗するごとに待機時間を指数的に増やす (1x, 2x, 3x delay)。
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    if attempt < max_retries - 1:
                        wait = delay * (attempt + 1)
                        logger.warning("Retry %d/%d after %ds: %s", attempt + 1, max_retries, wait, e)
                        time.sleep(wait)
                    else:
                        logger.error("All %d retries failed: %s", max_retries, e)
                        raise
        return wrapper
    return decorator

# ---------------------------------------------------------------------------
# ★ 改善 3-2: データバリデーション
# ---------------------------------------------------------------------------

_RESULT_TYPE_RANGES: dict[str, tuple[float, float]] = {
    "G":   (0, 20),
    "GA":  (0, 20),
    "xG":  (0, 15),
    "xGA": (0, 15),
    "PK":  (0, 5),  # 1試合あたりのPK獲得数 (npxG算出用の補助データ)
    "PKA": (0, 5),  # 1試合あたりの被PK数 (相手のPK獲得数。npxGA算出用)
}

def validate_match_record(record):
    """
    スプレッドシートに書き込む前にレコードの妥当性を検証する。
    不正なレコードは記録せず警告を出す。
    Returns True if valid, False otherwise.
    """
    try:
        if len(record) < 5:
            logger.warning("レコード列数不足: %s", record)
            return False
        date, team, ha, result_type, value = record[:5]
        if ha not in ("H", "A"):
            logger.warning("無効な H/A 値: '%s' in %s", ha, record)
            return False
        if result_type not in _RESULT_TYPE_RANGES:
            logger.warning("無効な ResultType: '%s' in %s", result_type, record)
            return False
        v = float(value)
        min_v, max_v = _RESULT_TYPE_RANGES[result_type]
        if not (min_v <= v <= max_v):
            logger.warning("異常値: %s=%s (range: %s-%s) in %s", result_type, v, min_v, max_v, record)
            return False
        return True
    except (ValueError, TypeError) as e:
        logger.warning("バリデーションエラー: %s in %s", e, record)
        return False

# ---------------------------------------------------------------------------
# ★ 改善 2-2: 冪等性チェック (既存データの確認)
# ---------------------------------------------------------------------------

def save_to_stats_csv(match_date: str, home_team: str, away_team: str, stats: dict) -> None:
    """
    試合の統計データ（Shots/Corners/Fouls）を data/stats.csv にワイド形式で追記する。
    results.csv（目的変数）とは分離した説明変数ファイル。
    """
    import csv
    os.makedirs(os.path.dirname(STATS_FILE), exist_ok=True)
    file_exists = os.path.exists(STATS_FILE)
    row = [
        match_date, home_team, away_team,
        stats.get("home_Shots",   ""),
        stats.get("away_Shots",   ""),
        stats.get("home_Corners", ""),
        stats.get("away_Corners", ""),
        stats.get("home_Fouls",   ""),
        stats.get("away_Fouls",   ""),
    ]
    with open(STATS_FILE, 'a', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow([
                "Match Date", "Home Team", "Away Team",
                "Home Shots", "Away Shots",
                "Home Corners", "Away Corners",
                "Home Fouls", "Away Fouls",
            ])
        writer.writerow(row)
    print(f"  → 統計データを {STATS_FILE} に追記しました。")


def get_existing_stats_pairs_for_date(target_date_str: str) -> set:
    """stats.csv に既記録の (Home Team, Away Team) ペアを返す（冪等性チェック用）。"""
    if not os.path.exists(STATS_FILE):
        return set()
    try:
        df = pd.read_csv(STATS_FILE, encoding='utf-8-sig')
        mask = df["Match Date"] == target_date_str
        return set(zip(df[mask]["Home Team"], df[mask]["Away Team"]))
    except Exception:
        return set()


def get_existing_teams_for_date(target_date_str, config=None):
    """
    ローカル CSV から対象日の既記録チームセットを取得する (ネットワーク不要)。
    config 引数は後方互换のために残すが使用しない。
    """
    if not os.path.exists(DATA_FILE):
        return set()
    try:
        df = pd.read_csv(DATA_FILE, encoding='utf-8-sig')
        if "Team" not in df.columns or "Match Date" not in df.columns:
            return set()
        return set(df[df["Match Date"] == target_date_str]["Team"].unique())
    except Exception as e:
        logger.warning("CSV 済存確認に失敗 (冪等性チェックをスキップ): %s", e)
        return set()

# ---------------------------------------------------------------------------
# Google Spreadsheet への書き込み (gws-cli)
# ---------------------------------------------------------------------------

def save_to_csv(records):
    """
    バリデーション済みレコードをローカル CSV に追記する (真実の源況への書き込み)。
    """
    import csv
    valid_records = [r for r in records if validate_match_record(r)]
    skipped = len(records) - len(valid_records)
    if skipped:
        logger.warning("%d 件のレコードをバリデーションで除外", skipped)
    if not valid_records:
        logger.warning("書き込むレコードがありません")
        return

    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    file_exists = os.path.exists(DATA_FILE)
    with open(DATA_FILE, 'a', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["Match Date", "Team", "Home or Away", "Result Type", "Value"])
        writer.writerows(valid_records)
    logger.info("%d 行を %s に追記", len(valid_records), DATA_FILE)


def save_to_spreadsheet(records, config):
    """
    サイドカー: バリデーション済みレコードを Google Sheets に追記する (表示層へのミラーリング)。
    パイプラインをブロックしないようエラーをサイレントに処理する。
    """
    valid_records = [r for r in records if validate_match_record(r)]
    if not valid_records:
        return

    sheet_id   = config["spreadsheet_id"]
    sheet_name = get_sheet_name(config, "results")

    params_json = json.dumps({
        "spreadsheetId":    sheet_id,
        "range":            sheet_name,
        "valueInputOption": "USER_ENTERED",
    })
    body_json = json.dumps({"values": valid_records})
    command   = [
        "gws", "sheets", "spreadsheets", "values", "append",
        "--params", params_json,
        "--json",   body_json,
    ]
    logger.info("gws append: %d rows", len(valid_records))
    try:
        result = subprocess.run(command, check=True, capture_output=True, text=True)
        if result.stdout:
            logger.debug("gws: %s", result.stdout.strip()[:120])
    except FileNotFoundError:
        logger.error("'gws' コマンドが見つかりません")
    except subprocess.CalledProcessError as e:
        logger.error("gws コマンド失敗: %s", e.stderr)


def _normalize_result_date(value):
    """日付表記の揺れ (例: '2026/08/07' 対 Sheets側の表示形式) を吸収する。"""
    for fmt in ("%Y/%m/%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except (ValueError, TypeError):
            continue
    return value


def _result_row_key(row):
    """
    行の同一性比較用キー。USER_ENTERED でシートに書き込むと Sheets 側が
    数値・日付として正規化する (例: Value "1.10" → 1.1、末尾ゼロが落ちる) ため、
    ローカルCSVの生文字列とそのまま突き合わせると別レコード扱いになり
    バックフィルが際限なく重複追記してしまう。日付・数値それぞれを
    正規化してから比較することで、表記の違いだけを理由にした誤検知を防ぐ。
    """
    date, team, ha, result_type, value = row[0], row[1], row[2], row[3], row[4]
    try:
        value_key = round(float(value), 6)
    except (TypeError, ValueError):
        value_key = value
    return (_normalize_result_date(date), team, ha, result_type, value_key)


def backfill_results_sheet(config):
    """
    data/results.csv (真実の源泉) と Google Sheets 'results' シートを突き合わせ、
    シート側に欠落している行を追記する。gws認証エラー等でミラーリングが
    失敗した日があっても、翌日以降のパイプライン実行時に自動で差分を埋める
    自己修復ステップ。CSV自体は常に成功しているため、この比較だけで
    「いつ・どの行が失敗したか」を追跡する専用の状態ファイルは不要。
    """
    if not os.path.exists(DATA_FILE):
        return

    import csv
    with open(DATA_FILE, "r", newline='', encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        next(reader, None)  # ヘッダー行をスキップ
        local_rows = [row for row in reader if row]

    # results.csv は全シーズン分の履歴を含むため、現シーズン開始日以降の行のみを対象にする
    # (season_start_date 未設定の場合は後方互換として全行を対象とする)
    season_start_date = config.get("season_start_date")
    if season_start_date:
        season_start = datetime.strptime(season_start_date, "%Y-%m-%d")
        local_rows = [
            row for row in local_rows
            if row and datetime.strptime(row[0], "%Y/%m/%d") >= season_start
        ]

    if not local_rows:
        return

    sheet_id   = config["spreadsheet_id"]
    sheet_name = get_sheet_name(config, "results")
    params_json = json.dumps({
        "spreadsheetId": sheet_id,
        "range":         f"{sheet_name}!A2:E",
    })
    try:
        result = subprocess.run(
            ["gws", "sheets", "spreadsheets", "values", "get", "--params", params_json],
            check=True, capture_output=True, text=True,
        )
        sheet_values = json.loads(result.stdout).get("values", [])
    except FileNotFoundError:
        logger.error("'gws' コマンドが見つかりません (バックフィルをスキップ)")
        return
    except (subprocess.CalledProcessError, json.JSONDecodeError) as e:
        logger.error("Result シートの既存データ取得に失敗、バックフィルをスキップ: %s", e)
        return

    sheet_set = {_result_row_key(row) for row in sheet_values if len(row) >= 5}
    missing   = [row for row in local_rows if _result_row_key(row) not in sheet_set]

    if not missing:
        logger.info("Result シートのバックフィル: 差分なし")
        return

    logger.info("Result シートに %d 行の欠落を検出、バックフィルします", len(missing))
    save_to_spreadsheet(missing, config)


# ---------------------------------------------------------------------------
# 新サイト構造 (Next.js, 2026年8月〜) からのデータ抽出
# ---------------------------------------------------------------------------
#
# 試合詳細ページ: https://www.jleague.jp/match/j1/{year}/{MMDD}{NN}/
# 試合一覧ページ: https://www.jleague.jp/j1/match/search-list/?category=j1
#
# xG(ゴール期待値)は「試合速報」タブの「この試合のシュート：N本、枠内シュート：M本、
# ゴール期待値：X.XX」という文言にのみ存在する。この文言だけではホーム/アウェイどちらの
# チームか判別できないため、各ウィジェットに添えられたチームロゴのCSSスプライト位置
# (team_emb_l.webp の background-position) を、試合一覧ページの同スプライト位置と
# 突き合わせて home/away を判定する。

def get_fixtures_url(config):
    """リーグ別の試合一覧URLを組み立てる (J1/J2/J3対応)。"""
    category = config.get("fixture_category", "j1")
    return f"https://www.jleague.jp/{category}/match/search-list/?category={category}"

_SPRITE_POS_RE = re.compile(r'background-position:\s*(-?\d+)px\s*(-?\d+)px')
_XG_TEXT_RE = re.compile(
    r"(この試合のシュート|ここまでのシュート):"
    r"(\d+)本、枠内シュート:(\d+)本、ゴール期待値:([\d.]+)"
)


def parse_sprite_position(style_text):
    """style属性の文字列から team_emb_*.webp の background-position (x, y) を抽出する。"""
    if not style_text:
        return None
    m = _SPRITE_POS_RE.search(style_text)
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)))


def parse_xg_widget_text(text):
    """
    「(この試合の|ここまでの)シュート：N本、枠内シュート：M本、ゴール期待値：X.XX」を抽出する。
    Returns: dict{label, shots, on_target, xg} または None
    """
    if not text:
        return None
    m = _XG_TEXT_RE.search(normalize_text(text))
    if not m:
        return None
    label, shots, on_target, xg = m.groups()
    return {"label": label, "shots": shots, "on_target": on_target, "xg": xg}


def extract_match_xg_stats(widget_infos):
    """
    試合速報タブの「シュート」ウィジェット群 (各要素は {"sprite": (x,y), "text": str})
    から、チームロゴのスプライト位置をキーにxG統計を集約する。
    「この試合のシュート」(Full Time確定値) を優先し、無ければ同一spriteの最後に
    出現した「ここまでのシュート」(試合終了直前の途中経過) にフォールバックする。
    """
    final, fallback = {}, {}
    for info in widget_infos:
        parsed = parse_xg_widget_text(info.get("text"))
        sprite = info.get("sprite")
        if not parsed or not sprite:
            continue
        sprite = tuple(sprite)
        if parsed["label"] == "この試合のシュート":
            final[sprite] = parsed
        else:
            fallback[sprite] = parsed
    for sprite, val in fallback.items():
        final.setdefault(sprite, val)
    return final


def extract_fixture_cards(page):
    """
    試合一覧ページ(現在表示中の期間)から、日付見出しと試合カードを document 順に
    突き合わせて [{date, href, homeName, awayName, homeSprite, awaySprite,
    homeScore, awayScore, finished, live}, ...] を返す。
    中間のラッパーdiv構造に依存しないよう、h2(日付見出し)とaリンク(試合カード)を
    document順に走査し「直近のh2の日付」を各カードに割り当てる方式を採る。
    チームロゴのCSSスプライト位置(style文字列)はJS側では解析せず生のまま持ち帰り、
    Python側の parse_sprite_position() で解析する(解析ロジックをテスト可能な
    純粋関数に一本化するため)。
    """
    raw_cards = page.evaluate(r"""
        () => {
            const dateRe = /(\d{4}\/\d{1,2}\/\d{1,2})/;
            function spriteStyle(el) {
                if (!el) return null;
                const bg = el.querySelector('[aria-hidden="true"]');
                return bg ? bg.getAttribute('style') : null;
            }
            function teamName(el) {
                if (!el) return null;
                const sp = el.querySelector('.m-schedule__team-name[data-media="sp"]');
                return sp ? sp.innerText.trim() : null;
            }
            const nodes = Array.from(document.querySelectorAll('h2, a.m-schedule__link'));
            let currentDate = null;
            const cards = [];
            for (const node of nodes) {
                if (node.tagName === 'H2') {
                    const m = node.innerText.match(dateRe);
                    if (m) currentDate = m[1];
                    continue;
                }
                const homeEl = node.querySelector('.m-schedule__team-home');
                const awayEl = node.querySelector('.m-schedule__team-away');
                const scoreEls = node.querySelectorAll('.m-schedule__score');
                cards.push({
                    date: currentDate,
                    href: node.getAttribute('href'),
                    homeName: teamName(homeEl),
                    awayName: teamName(awayEl),
                    homeSpriteStyle: spriteStyle(homeEl),
                    awaySpriteStyle: spriteStyle(awayEl),
                    homeScore: scoreEls[0] ? scoreEls[0].innerText.trim() : null,
                    awayScore: scoreEls[1] ? scoreEls[1].innerText.trim() : null,
                    finished: !!node.querySelector('.m-schedule__game-over-text'),
                    live: !!node.querySelector('.m-schedule__status-live'),
                });
            }
            return cards;
        }
    """)
    for card in raw_cards:
        card["homeSprite"] = parse_sprite_position(card.pop("homeSpriteStyle"))
        card["awaySprite"] = parse_sprite_position(card.pop("awaySpriteStyle"))
    return raw_cards


def _parse_card_date(date_str):
    """カードの日付文字列 ('YYYY/M/D' 形式) を datetime に変換する。失敗時は None。"""
    try:
        y, m, d = date_str.split("/")
        return datetime(int(y), int(m), int(d))
    except (ValueError, AttributeError):
        return None


def locate_date_cards(page, target_date, max_back=60):
    """
    試合一覧ページで対象日のカードを探す。見つからなければ「前の期間」ボタンを
    クリックして遡る。

    ★ シーズン開幕直後まで遡る一括バックフィル (bulk_scrape.py) に対応するため、
    固定回数(旧: max_back=3)ではなく、表示中カードの最古日付が target_date を
    下回った時点で「その日は元々試合が無い(オフ日)」と判定して早期終了する。
    まだ target_date に届いていない(表示中カードが全て target_date より新しい)
    場合のみ遡り続ける。max_back は無限ループ防止の安全上限。
    """
    target_str = f"{target_date.year}/{target_date.month}/{target_date.day}"
    for attempt in range(max_back + 1):
        cards = extract_fixture_cards(page)
        matched = [c for c in cards if c["date"] == target_str]
        if matched:
            return matched

        card_dates = [d for d in (_parse_card_date(c["date"]) for c in cards) if d is not None]
        if card_dates and min(card_dates) <= target_date:
            # 表示範囲が target_date 以前まで到達済み → 該当日に試合が無い(オフ日)と確定
            break

        if attempt < max_back:
            try:
                page.locator('[aria-label="前の期間"]').first.click(timeout=5000)
                page.wait_for_timeout(2000)
            except Exception as e:
                logger.warning("「前の期間」ボタンのクリックに失敗: %s", e)
                break
    return []


def extract_commentary_widget_infos(page, keyword):
    """
    試合速報タブの `.o-commentary-widget` から、本文に keyword を含むものを
    (sprite, text) のリストとして document 順に取得する。
    スプライト位置の解析は parse_sprite_position() に委譲する。
    """
    raw = page.evaluate(r"""
        (keyword) => {
            const widgets = Array.from(document.querySelectorAll('.o-commentary-widget'));
            const results = [];
            for (const w of widgets) {
                const p = w.querySelector('.o-commentary-widget__content p');
                if (!p || !p.innerText.includes(keyword)) continue;
                const spriteEl = w.querySelector('[aria-hidden="true"]');
                if (!spriteEl) continue;
                results.push({style: spriteEl.getAttribute('style'), text: p.innerText});
            }
            return results;
        }
    """, keyword)
    infos = []
    for item in raw:
        sprite = parse_sprite_position(item.get("style"))
        if sprite:
            infos.append({"sprite": sprite, "text": item.get("text")})
    return infos


def extract_xg_widget_infos(page):
    """試合速報タブから「シュート」に言及するウィジェットの (sprite, text) を全て取得する。"""
    return extract_commentary_widget_infos(page, "シュート")


def count_pk_awards(widget_infos):
    """
    「ＰＫを獲得」ウィジェット群 (各要素は {"sprite": (x,y), "text": str}) から、
    チームロゴのスプライト位置ごとのPK獲得数を集計する
    (npxG = xG - PK数×固定値 の算出用)。
    """
    counts = {}
    for info in widget_infos:
        sprite = info.get("sprite")
        if not sprite:
            continue
        sprite = tuple(sprite)
        counts[sprite] = counts.get(sprite, 0) + 1
    return counts


def count_pk_awards_by_sprite(page):
    """
    試合速報タブの「ＰＫを獲得」ウィジェットから、チームロゴのスプライト位置ごとの
    PK獲得数を集計する。
    PKで得点した場合の "GOAL!" ウィジェットは「ＰＫのキッカーは...」という
    別文言・別DOM構造 (.m-play-widget) になるため対象外だが、PKは獲得した
    時点で必ず「ＰＫを獲得」ウィジェットが1件生成されるため、決着(成功/失敗)に
    関わらずPK試行数を過不足なく数えられる。
    """
    return count_pk_awards(extract_commentary_widget_infos(page, "ＰＫを獲得"))


def extract_match_stats_from_stats_tab(page) -> dict:
    """
    「スタッツ」タブからシュート数・コーナーキック数・ファウル数を取得する。
    ラベルとhome/away値が同じ行要素にまとまっている構造(.o-team-comparison__stats-item)
    を前提に、ラベル文字列をキーとして取得する（表示順序には依存しない）。
    取得できない場合は空辞書を返す（stats.csvは説明変数の補助データのため必須ではない）。
    """
    stats: dict = {}
    try:
        rows = page.evaluate(r"""
            () => {
                const rows = Array.from(document.querySelectorAll('.o-team-comparison__stats-item'));
                return rows.map(row => {
                    const label = row.querySelector('[class*="stats-title"]');
                    const home  = row.querySelector('[class*="stats-info--home"]');
                    const away  = row.querySelector('[class*="stats-info--away"]');
                    return {
                        label: label ? label.innerText.trim() : null,
                        home:  home  ? home.innerText.trim()  : null,
                        away:  away  ? away.innerText.trim()  : null,
                    };
                });
            }
        """)
        by_label = {r["label"]: r for r in rows if r["label"]}
        mapping = [("シュート数", "Shots"), ("コーナーキック", "Corners"), ("ファウル", "Fouls")]
        for label, key in mapping:
            row = by_label.get(label)
            if row and row["home"] is not None and row["away"] is not None:
                stats[f"home_{key}"] = row["home"]
                stats[f"away_{key}"] = row["away"]
    except Exception as e:
        logger.warning("統計データ取得失敗 (スキップ): %s", e)
    if not stats:
        logger.warning("統計データ (シュート数/CK/ファウル) が見つかりませんでした")
    return stats


# ---------------------------------------------------------------------------
# ★ 改善 2-3: リトライ付きページナビゲーション
# ---------------------------------------------------------------------------

@with_retry(max_retries=3, delay=4)
def goto_with_retry(page, url, timeout=30000, wait_ms=5000):
    """ページ遷移をリトライ付きで実行する"""
    page.goto(url, wait_until="domcontentloaded", timeout=timeout)
    page.wait_for_timeout(wait_ms)

# ---------------------------------------------------------------------------
# メイン処理
# ---------------------------------------------------------------------------

def scrape_daily_matches(target_date_str, config):
    target_date = datetime.strptime(target_date_str, "%Y/%m/%d")

    # ★ 改善 2-2: 冪等性チェック — 当日データが既に記録されているチームを取得
    print(f"[INFO] 冪等性チェック: {target_date_str} の既存データを確認中...")
    existing_teams = get_existing_teams_for_date(target_date_str, config)
    if existing_teams:
        print(f"[INFO] 既記録チーム ({len(existing_teams)}チーム): {sorted(existing_teams)}")
    else:
        print("[INFO] 既存データなし。全試合をスクレイピングします。")

    all_records = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        )
        page = context.new_page()

        fixtures_url = get_fixtures_url(config)
        print(f"[INFO] 試合一覧へアクセス: {fixtures_url}")
        try:
            goto_with_retry(page, fixtures_url, wait_ms=3000)
        except Exception as e:
            print(f"[ERROR] 試合一覧ページへのアクセスに失敗しました: {e}")
            browser.close()
            return

        cards = locate_date_cards(page, target_date)
        if not cards:
            print(f"[WARN] {target_date_str} の試合が試合一覧に見つかりませんでした。")
            browser.close()
            return

        finished_cards = [c for c in cards if c["finished"]]
        skipped = len(cards) - len(finished_cards)
        if skipped:
            print(f"[INFO] {skipped} 試合は未終了のためスキップします。")
        print(f"[INFO] {len(finished_cards)} 試合を検出しました")

        for card in finished_cards:
            home_raw = card["homeName"]
            away_raw = card["awayName"]
            if not home_raw or not away_raw:
                print(f"[WARN] チーム名が取得できませんでした (href={card['href']})。スキップ")
                continue

            home_team = get_mapped_team(home_raw, config["team_mapping"])
            away_team = get_mapped_team(away_raw, config["team_mapping"])

            # ★ 改善 2-2: 既に記録済みのチームはスキップ
            if home_team in existing_teams or away_team in existing_teams:
                print(f"[SKIP] {home_team} vs {away_team} は既に記録済みです。")
                continue

            home_sprite = tuple(card["homeSprite"]) if card["homeSprite"] else None
            away_sprite = tuple(card["awaySprite"]) if card["awaySprite"] else None
            if home_sprite is None or away_sprite is None:
                print(f"[WARN] {home_team} vs {away_team}: チームロゴ座標が取得できませんでした。スキップ")
                continue

            home_g = normalize_text(card["homeScore"] or "0")
            away_g = normalize_text(card["awayScore"] or "0")

            match_url = "https://www.jleague.jp" + card["href"]
            print(f"\n[INFO] 試合詳細ページ: {match_url}")
            try:
                goto_with_retry(page, match_url, wait_ms=3000)
            except Exception as e:
                print(f"[WARN] 試合詳細ページ遷移失敗 (スキップ): {e}")
                continue

            try:
                page.get_by_role("tab", name="試合速報").click(timeout=8000)
                page.wait_for_timeout(2000)
            except Exception as e:
                print(f"[WARN] 試合速報タブへの切替失敗 (スキップ): {e}")
                continue

            widget_infos = extract_xg_widget_infos(page)
            xg_by_sprite = extract_match_xg_stats(widget_infos)
            home_stats   = xg_by_sprite.get(home_sprite)
            away_stats   = xg_by_sprite.get(away_sprite)
            if not home_stats or not away_stats:
                print(f"[WARN] xG データが取得できませんでした: {match_url}")
                continue

            home_xg = home_stats["xg"]
            away_xg = away_stats["xg"]

            pk_counts_by_sprite = count_pk_awards_by_sprite(page)
            home_pk = pk_counts_by_sprite.get(home_sprite, 0)
            away_pk = pk_counts_by_sprite.get(away_sprite, 0)

            records = [
                [target_date_str, home_team, "H", "G",   home_g],
                [target_date_str, home_team, "H", "GA",  away_g],
                [target_date_str, home_team, "H", "xG",  home_xg],
                [target_date_str, home_team, "H", "xGA", away_xg],
                [target_date_str, home_team, "H", "PK",  home_pk],
                [target_date_str, home_team, "H", "PKA", away_pk],
                [target_date_str, away_team, "A", "G",   away_g],
                [target_date_str, away_team, "A", "GA",  home_g],
                [target_date_str, away_team, "A", "xG",  away_xg],
                [target_date_str, away_team, "A", "xGA", home_xg],
                [target_date_str, away_team, "A", "PK",  away_pk],
                [target_date_str, away_team, "A", "PKA", home_pk],
            ]
            all_records.extend(records)

            # 統計データ（説明変数）は data/stats.csv に別保存 — results.csv は変えない
            try:
                page.get_by_role("tab", name="スタッツ").click(timeout=8000)
                page.wait_for_timeout(2000)
                stats_data = extract_match_stats_from_stats_tab(page)
                existing_stats = get_existing_stats_pairs_for_date(target_date_str)
                if stats_data and (home_team, away_team) not in existing_stats:
                    save_to_stats_csv(target_date_str, home_team, away_team, stats_data)
            except Exception as e:
                print(f"[WARN] 統計データ取得失敗 (スキップ): {e}")

        browser.close()

    if all_records:
        print(f"\n[INFO] {len(all_records)} レコードを保存します...")
        # ① CSV へ書き込む (真実の源況、常に実行)
        save_to_csv(all_records)
        # ② Sheets にミラーリング (表示層、失敗してもパイプラインは継続)
        try:
            save_to_spreadsheet(all_records, config)
        except Exception as e:
            print(f"[WARN] Sheetsへのミラーリング失敗 (無視): {e}")
        print("[INFO] 完了!")
    else:
        print("\n[INFO] 書き込む新規データがありませんでした。")


def fetch_upcoming_matches(config):
    """
    次節の対戦カードを取得し、20_prediction/input/match_list.txt を更新する。
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(user_agent="Mozilla/5.0")
        page    = context.new_page()

        fixtures_url = get_fixtures_url(config)
        print(f"[INFO] 試合一覧へアクセス: {fixtures_url}")
        try:
            goto_with_retry(page, fixtures_url, wait_ms=3000)
        except Exception as e:
            print(f"[ERROR] スケジュールページへのアクセスに失敗: {e}")
            browser.close()
            return

        upcoming = []
        try:
            for _ in range(4):  # 表示件数が足りなければ「次の期間」で追加取得
                cards = extract_fixture_cards(page)
                for card in cards:
                    if card["finished"] or card["live"]:
                        continue
                    home_raw, away_raw = card["homeName"], card["awayName"]
                    if not home_raw or not away_raw:
                        continue
                    home = get_mapped_team(home_raw, config["team_mapping"])
                    away = get_mapped_team(away_raw, config["team_mapping"])
                    pair = (home, away)
                    if pair not in upcoming:
                        upcoming.append(pair)
                    if len(upcoming) >= 10:
                        break
                if len(upcoming) >= 10:
                    break
                try:
                    page.locator('[aria-label="次の期間"]').first.click(timeout=5000)
                    page.wait_for_timeout(2000)
                except Exception:
                    break

            output_file = config.get("match_list_file", "./input/match_list.txt")
            os.makedirs(os.path.dirname(output_file), exist_ok=True)
            with open(output_file, "w", encoding="utf-8") as f:
                for h, a in upcoming:
                    f.write(f"{h}, {a}\n")
            logger.info("%d 試合の対戦カードを %s に保存", len(upcoming), output_file)
        except Exception as e:
            logger.error("今後の試合取得失敗: %s", e)

        browser.close()

# ---------------------------------------------------------------------------
# スクリプト実行部
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    lib.setup_logging()

    # --league {j1,j2,j3} を他の引数(--upcoming, 日付)より先に取り出す (デフォルト j1、後方互換)
    league = "j1"
    if "--league" in sys.argv:
        idx = sys.argv.index("--league")
        league = sys.argv[idx + 1]
        del sys.argv[idx:idx + 2]

    config = load_config(league=league)

    # J1/J2/J3 でデータ保存先が衝突しないよう、リーグ別のCSVパスを反映する
    DATA_FILE  = config.get("data_file", DATA_FILE)
    STATS_FILE = config.get("stats_file", STATS_FILE)

    if "--upcoming" in sys.argv:
        logger.info("次の対戦カードを取得します...")
        fetch_upcoming_matches(config)
    else:
        if len(sys.argv) > 1:
            target_date_input = sys.argv[1]
        else:
            target_date_input = (datetime.now() - timedelta(days=1)).strftime("%Y/%m/%d")

        print(f"[INFO] 対象日: {target_date_input}")
        scrape_daily_matches(target_date_input, config)

        logger.info("Result シートのバックフィルを確認します...")
        backfill_results_sheet(config)
