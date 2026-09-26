import subprocess
import json
import logging
import os
import pandas as pd
import numpy as np
from logging.handlers import RotatingFileHandler
from scipy.stats import poisson

# ---------------------------------------------------------------------------
# グローバル定数
# ---------------------------------------------------------------------------
CONFIG_FILE      = 'config.json'
DATA_FILE        = 'data/results.csv'   # 真実の源泉 (ローカル CSV)
MATCH_LIST_FILE  = './input/match_list.txt'
RECENT_GAMES_COUNT = 5  # 後方互換のために保持

# ★ 改善 1-1: ρ を正の値から負の値に修正
#   理論的根拠: ρ < 0 のとき τ(0,0) > 1, τ(1,1) > 1 となり、
#   0-0 と 1-1 の確率が独立ポアソンより増加する (実際のサッカーデータと整合)
#   旧: DIXON_COLES_RHO = 0.07  → 符号が逆で低スコアを不当に減らしていた
DIXON_COLES_RHO  = -0.07

# ★ 改善 1-2: 縮小推定 (Bayesian Shrinkage) のパラメータ
#   試合数が少ない序盤でも attack_rate / defense_rate を安定させる
SHRINKAGE_PRIOR_GAMES = 5   # リーグ平均 N 試合分の事前分布強度

# ★ 改善 1-3: 指数的時間減衰 (Exponential Time-Decay) のパラメータ
HALF_LIFE_DAYS = 90         # この日数で重みが 1/2 になる

LOG_FILE = 'pipeline.log'

# ---------------------------------------------------------------------------
# ロギング
# ---------------------------------------------------------------------------

logger = logging.getLogger(__name__)


def setup_logging(log_file: str = LOG_FILE, level: int = logging.DEBUG) -> None:
    """コンソール + ローテーティングファイルの2ハンドラを設定する。多重呼び出し安全。"""
    root = logging.getLogger()
    if root.handlers:
        return
    root.setLevel(level)
    fmt = logging.Formatter("%(asctime)s %(levelname)-8s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")
    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)
    root.addHandler(ch)
    fh = RotatingFileHandler(log_file, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)
    root.addHandler(fh)


# ---------------------------------------------------------------------------
# 設定・シート名ユーティリティ
# ---------------------------------------------------------------------------

def load_config(config_path=CONFIG_FILE, league="j1"):
    """
    設定ファイルを読み込む。SPREADSHEET_ID 環境変数で spreadsheet_id を上書き可能。

    "leagues" キーを持つ新フォーマット(J1/J2/J3対応)の場合は `league` 引数で
    指定したリーグの設定を展開し、共通の spreadsheet_id を注入したフラットな
    dict を返す(下流コードは従来通り config["sheets"] 等でアクセスできる)。
    "leagues" キーが無い旧フォーマットの場合はそのまま返す(後方互換)。
    """
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except FileNotFoundError:
        logger.error("Config not found at %s", config_path)
        return None

    if "leagues" in raw:
        if league not in raw["leagues"]:
            logger.error("Unknown league '%s' in %s", league, config_path)
            return None
        config = dict(raw["leagues"][league])
        config["spreadsheet_id"] = raw.get("spreadsheet_id")
    else:
        config = raw

    spreadsheet_id = os.environ.get("SPREADSHEET_ID")
    if spreadsheet_id:
        config["spreadsheet_id"] = spreadsheet_id
    return config


def get_sheet_name(config, key):
    """
    ★ 改善 3-3: config からシート名を取得する。新旧両フォーマットに対応。
    key: "results" | "expected_standings" | "match_probs" | "model_evaluation"
    """
    if "sheets" in config:
        return config["sheets"].get(key, key)
    # レガシー対応: "sheet_name" キーのみ持つ旧設定ファイル
    if key == "results":
        return config.get("sheet_name", "2026-27_Result")
    return key


# ---------------------------------------------------------------------------
# Google Spreadsheet 入出力
# ---------------------------------------------------------------------------

def read_from_spreadsheet(config, sheet_key="results"):
    """
    gws-cli を使って Google Sheets からデータを読み込む。
    sheet_key: config["sheets"] のキー (デフォルト: "results")
    """
    sheet_id   = config["spreadsheet_id"]
    sheet_name = get_sheet_name(config, sheet_key)

    params_json = json.dumps({
        "spreadsheetId": sheet_id,
        "range": f"{sheet_name}!A:F",
    })
    command = [
        "gws", "sheets", "spreadsheets", "values", "get",
        "--params", params_json,
    ]

    logger.info("Reading from Google Sheet: %s", sheet_name)
    try:
        result = subprocess.run(command, check=True, capture_output=True, text=True)
        data   = json.loads(result.stdout)
        values = data.get("values", [])
        if not values:
            return None

        # ヘッダー行の有無を自動判定 (最初のセルが文字列キーワードを含む場合はヘッダー)
        first_cell = str(values[0][0]).lower() if values else ""
        is_header  = any(kw in first_cell for kw in ("date", "match", "home", "team", "id"))
        rows       = values[1:] if is_header else values

        if not rows:
            return None

        # 列数に応じてカラム名を決定
        #   5 列 (旧フォーマット): Date, Team, H/A, ResultType, Value
        #   6 列 (MatchID 付き):   MatchID, Date, Team, H/A, ResultType, Value
        n_cols = max(len(r) for r in rows)
        if n_cols >= 6:
            cols = ["MatchID", "Match Date", "Team", "Home or Away", "Result Type", "Value"]
        else:
            cols = ["Match Date", "Team", "Home or Away", "Result Type", "Value"]

        # 行の長さを cols に合わせてパディング
        padded_rows = [r + [""] * (len(cols) - len(r)) for r in rows]
        df_long = pd.DataFrame(padded_rows, columns=cols)
        return df_long

    except Exception as e:
        logger.error("Error reading from Google Sheet '%s': %s", sheet_name, e)
        return None


def upload_to_spreadsheet(df, config, target_sheet="Predictions"):
    """予測結果を指定シートにアップロードする (既存データをクリアして上書き)"""
    sheet_id = config["spreadsheet_id"]
    records  = [df.columns.tolist()]
    records.extend(df.astype(str).values.tolist())

    params_json = json.dumps({
        "spreadsheetId": sheet_id,
        "range":          f"{target_sheet}!A1",
        "valueInputOption": "RAW",
    })
    clear_command = [
        "gws", "sheets", "spreadsheets", "values", "clear",
        "--params", json.dumps({"spreadsheetId": sheet_id, "range": f"{target_sheet}!A:Z"}),
    ]
    body_json     = json.dumps({"values": records})
    update_command = [
        "gws", "sheets", "spreadsheets", "values", "update",
        "--params", params_json,
        "--json",   body_json,
    ]

    logger.info("Uploading to %s ...", target_sheet)
    try:
        subprocess.run(clear_command,  check=True, capture_output=True)
        subprocess.run(update_command, check=True, capture_output=True)
        logger.info("Upload successful: %s", target_sheet)
    except Exception as e:
        logger.error("Error uploading to '%s': %s", target_sheet, e)


def append_to_spreadsheet(rows, config, target_sheet):
    """
    ★ 改善 4-2: 指定シートにデータを追記する (評価結果の蓄積用)。
    upload_to_spreadsheet と異なり既存データをクリアしない。
    """
    sheet_id    = config["spreadsheet_id"]
    params_json = json.dumps({
        "spreadsheetId":   sheet_id,
        "range":           target_sheet,
        "valueInputOption": "RAW",
    })
    body_json = json.dumps({"values": rows})
    command   = [
        "gws", "sheets", "spreadsheets", "values", "append",
        "--params", params_json,
        "--json",   body_json,
    ]
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
        logger.info("Appended %d row(s) to '%s'", len(rows), target_sheet)
    except Exception as e:
        logger.error("Error appending to '%s': %s", target_sheet, e)


# ---------------------------------------------------------------------------
# ローカル CSV 入出力 (真実の源況)
# ---------------------------------------------------------------------------

def read_from_csv(csv_path=DATA_FILE):
    """
    ローカル CSV から試合結果を読み込む (真実の源況へのアクセス)。
    ネットワーク不要・高速・オフライン実行可能。
    """
    try:
        df = pd.read_csv(csv_path, encoding='utf-8-sig')
        df.columns = df.columns.str.strip()
        return df
    except FileNotFoundError:
        logger.warning("Data file not found: %s", csv_path)
        return None


def append_to_csv(records, csv_path=DATA_FILE):
    """
    試合結果を CSV に追記する。
    列定義: Match Date, Team, Home or Away, Result Type, Value
    """
    import csv
    os.makedirs(os.path.dirname(csv_path), exist_ok=True)
    file_exists = os.path.exists(csv_path)
    with open(csv_path, 'a', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["Match Date", "Team", "Home or Away", "Result Type", "Value"])
        writer.writerows(records)
    logger.info("%d 行を %s に追記", len(records), csv_path)


# ---------------------------------------------------------------------------
# 基本計算
# ---------------------------------------------------------------------------

def calculate_points(home_goals, away_goals):
    """標準リーグポイントを計算する (勝=3, 分=1, 負=0)"""
    if home_goals > away_goals:
        return 3, 0
    elif away_goals > home_goals:
        return 0, 3
    else:
        return 1, 1


def calculate_npxg(xg, pk_count, pk_xg_value=0.76):
    """
    PK分を差し引いた近似 non-penalty xG (npxG) を計算する。

    jleague.jp はシュート単位のxG内訳を公開していないため、PK1本あたり
    固定値(デフォルト0.76、config.json の pk_xg_value で調整可能)を
    差し引く近似値であり、シュートごとの厳密なxGではない。表示用の
    補助指標であり、予測モデル(Dixon-Coles)の入力には使用しない。
    """
    return max(xg - pk_count * pk_xg_value, 0)


# ---------------------------------------------------------------------------
# ★ 改善 1-1: Dixon-Coles τ (tau) 関数
# ---------------------------------------------------------------------------

def tau_dc(x, y, lam, mu, rho):
    """
    Dixon-Coles (1997) の補正関数 τ。
    低スコア試合 (0-0, 1-0, 0-1, 1-1) の確率を独立ポアソン分布から修正する。

    Parameters:
        x   : ホームゴール数
        y   : アウェイゴール数
        lam : ホームの期待ゴール数 λ
        mu  : アウェイの期待ゴール数 μ
        rho : 補正係数 ρ (負を推奨: 低スコア試合の過剰発生を捉える)

    ρ < 0 のとき:
        τ(0,0) = 1 - λμρ > 1  → 0-0 の確率が増加 ✓
        τ(1,0) = 1 + μρ  < 1  → 1-0 の確率が減少 ✓
        τ(0,1) = 1 + λρ  < 1  → 0-1 の確率が減少 ✓
        τ(1,1) = 1 - ρ   > 1  → 1-1 の確率が増加 ✓
    """
    if   x == 0 and y == 0: return 1 - lam * mu * rho
    elif x == 1 and y == 0: return 1 + mu  * rho
    elif x == 0 and y == 1: return 1 + lam * rho
    elif x == 1 and y == 1: return 1 - rho
    return 1.0


# ---------------------------------------------------------------------------
# ★ 改善 1-4: ホームアドバンテージ (乗算型)
# ---------------------------------------------------------------------------

def calculate_home_advantage_factor(df):
    """
    ホームアドバンテージを乗算係数として計算する。
    例: 1.10 = ホームチームはアウェイ比 +10% の xG を期待できる。

    旧 calculate_home_advantage() の加算型から変更。
    乗算型は λ の大小によらずスケール不変で理論的に望ましい。
    """
    home_xg_avg = df[df["Home or Away"] == "H"]["xG"].mean()
    away_xg_avg = df[df["Home or Away"] == "A"]["xG"].mean()
    if pd.isna(away_xg_avg) or away_xg_avg == 0:
        return 1.0
    return float(home_xg_avg / away_xg_avg)


def calculate_home_advantage(df):
    """[後方互換] 加算型のホームアドバンテージを返す"""
    home_xg_avg = df[df["Home or Away"] == "H"]["xG"].mean()
    away_xg_avg = df[df["Home or Away"] == "A"]["xG"].mean()
    return float(home_xg_avg - away_xg_avg)


# ---------------------------------------------------------------------------
# ★ 改善 1-2 & 1-3: チーム強度計算 (縮小推定 + 指数時間減衰)
# ---------------------------------------------------------------------------

def calculate_team_strengths(df,
                              recent_games_count=RECENT_GAMES_COUNT,
                              recent_weight=None,
                              half_life_days=HALF_LIFE_DAYS,
                              shrinkage_prior=SHRINKAGE_PRIOR_GAMES):
    """
    チームの攻撃・守備強度を計算する。

    ★ 改善点:
      [1-3] 指数的時間減衰: 直近の試合ほど高い重みを付与する
            (旧: 直近N試合 vs 残りといった二分法を廃止)
      [1-2] ベイズ縮小推定: 試合数が少ない序盤でもリーグ平均に向かって
            attack_rate / defense_rate を正則化する
      finishing_factor / goalkeeping_factor: 実際の得失点傾向でxGを補正

    引数の recent_games_count, recent_weight は後方互換のために残すが使用しない。
    """
    df = df.copy().sort_values("Match Date", ascending=True)

    # --- 指数時間減衰重みの計算 ---
    latest_date    = df["Match Date"].max()
    df["days_ago"]    = (latest_date - df["Match Date"]).dt.days
    df["time_weight"] = np.exp(-np.log(2) * df["days_ago"] / half_life_days)

    league_avg_xG  = float(df["xG"].mean())
    league_avg_xGA = float(df["xGA"].mean())

    def _weighted_mean(g, col):
        w_total = g["time_weight"].sum()
        return float((g[col] * g["time_weight"]).sum() / w_total) if w_total > 0 else 0.0

    # チームごとの加重平均 xG / xGA
    team_agg = (
        df.groupby("Team")
        .apply(lambda g: pd.Series({
            "n":            len(g),
            "weighted_xG":  _weighted_mean(g, "xG"),
            "weighted_xGA": _weighted_mean(g, "xGA"),
        }))
        .reset_index()
    )

    # --- ベイズ縮小推定 ---
    # n が小さい (序盤) ほどリーグ平均に引き寄せる
    n = team_agg["n"]
    team_agg["shrunk_xG"] = (
        team_agg["weighted_xG"] * n + league_avg_xG  * shrinkage_prior
    ) / (n + shrinkage_prior)
    team_agg["shrunk_xGA"] = (
        team_agg["weighted_xGA"] * n + league_avg_xGA * shrinkage_prior
    ) / (n + shrinkage_prior)

    team_strengths = team_agg.set_index("Team")

    # チームレベルの G/xG (finishing luck) はシーズン間の持続性が低いため使用しない。
    # リーグ全体の avg_finishing のみ xG モデルのシステマチックなバイアス補正として使用する。
    avg_finishing          = df["G"].sum() / max(df["xG"].sum(), 0.01)
    adjusted_league_avg_xG = league_avg_xG * avg_finishing

    team_strengths["adjusted_pred_xG"]  = team_strengths["shrunk_xG"]
    team_strengths["adjusted_pred_xGA"] = team_strengths["shrunk_xGA"]

    team_strengths["attack_rate"]  = (
        team_strengths["shrunk_xG"]  / max(adjusted_league_avg_xG, 0.01)
    )
    team_strengths["defense_rate"] = (
        team_strengths["shrunk_xGA"] / max(adjusted_league_avg_xG, 0.01)
    )
    team_strengths["league_avg_xG"] = adjusted_league_avg_xG

    return team_strengths


def get_dynamic_recent_weight(current_matchday):
    """[後方互換] 動的な recent_weight を返す (現在は時間減衰方式に移行済み)"""
    season_points_x  = [10, 25, 33]
    optimal_weights_y = [0.2, 0.8, 0.3]
    return float(np.interp(current_matchday, season_points_x, optimal_weights_y))


# ---------------------------------------------------------------------------
# データ前処理
# ---------------------------------------------------------------------------

def load_and_preprocess_data(source=None, config=None):
    """
    ローカル CSV または DataFrame を幅広フォーマットに変換する。
    source=None の場合は DATA_FILE (真実の源況 CSV) から自動読み込む。
    config が指定されている場合は config["data_file"] (リーグ別CSV) を優先する。
    """
    if source is None:
        csv_path = config.get("data_file") if config else None
        source = read_from_csv(csv_path) if csv_path else read_from_csv()
        if source is None:
            return None

    # 列名の正規化 (旧フォーマット互換)
    df_long = source.rename(columns={
        "Date":        "Match Date",
        "H/A":         "Home or Away",
        "ResultType":  "Result Type",
    })

    df_long["Value"] = pd.to_numeric(df_long["Value"], errors="coerce")
    df_long.dropna(subset=["Value"], inplace=True)
    df_long["Match Date"] = pd.to_datetime(df_long["Match Date"], format="mixed")

    df_wide = df_long.pivot_table(
        index=["Match Date", "Team", "Home or Away"],
        columns="Result Type",
        values="Value",
    ).reset_index()

    return df_wide


# ---------------------------------------------------------------------------
# ★ 改善 1-1 & 1-4: スコア予測 (τ関数 + 乗算型ホームアドバンテージ)
# ---------------------------------------------------------------------------

def predict_match_score(home_team, away_team, strengths, home_advantage_factor, rho):
    """
    ポアソン分布 + Dixon-Coles τ関数補正でスコア確率行列を予測する。

    ★ 変更点:
      - home_advantage_factor を加算型から乗算型に変更
      - τ関数を tau_dc() に統一 (実装を一元化)
      - score_matrix を返すように変更 (旧: None を返していた)

    Returns:
        score_matrix : shape (max_goals, max_goals) の確率行列
        summary      : dict {home_xg, away_xg, home_win_prob, draw_prob, away_win_prob}
    """
    summary = {
        "home_xg": 0.0, "away_xg": 0.0,
        "home_win_prob": 0.0, "draw_prob": 0.0, "away_win_prob": 0.0,
    }
    if home_team not in strengths.index or away_team not in strengths.index:
        return None, summary

    home_s = strengths.loc[home_team]
    away_s = strengths.loc[away_team]
    league_avg_xG = float(strengths["league_avg_xG"].iloc[0])

    # ★ 乗算型ホームアドバンテージ
    lambda_home = home_s["attack_rate"] * away_s["defense_rate"] * league_avg_xG * home_advantage_factor
    lambda_away = away_s["attack_rate"] * home_s["defense_rate"] * league_avg_xG

    summary["home_xg"] = float(lambda_home)
    summary["away_xg"] = float(lambda_away)

    max_goals       = 10
    score_matrix    = np.outer(
        poisson.pmf(range(max_goals), lambda_home),
        poisson.pmf(range(max_goals), lambda_away),
    )

    # ★ Dixon-Coles τ関数 (低スコア 4 マスのみ補正)
    if rho != 0:
        for hg in range(2):
            for ag in range(2):
                score_matrix[hg, ag] *= tau_dc(hg, ag, lambda_home, lambda_away, rho)
        score_matrix[score_matrix < 0] = 0.0
        total = score_matrix.sum()
        if total > 0:
            score_matrix /= total

    summary["home_win_prob"] = float(np.sum(np.tril(score_matrix, -1)))
    summary["draw_prob"]     = float(np.sum(np.diag(score_matrix)))
    summary["away_win_prob"] = float(np.sum(np.triu(score_matrix, 1)))

    return score_matrix, summary


# ---------------------------------------------------------------------------
# ★ 改善 4-1: 特定スコアの実現確率 (optimize_rho.py 用)
# ---------------------------------------------------------------------------

def calculate_match_probability(home_team, away_team, strengths,
                                home_advantage_factor, rho,
                                home_goals, away_goals):
    """
    特定スコア (home_goals - away_goals) が実現する確率を返す。
    optimize_rho.py の対数尤度最大化で使用する。
    """
    if home_team not in strengths.index or away_team not in strengths.index:
        return 1e-10

    home_s = strengths.loc[home_team]
    away_s = strengths.loc[away_team]
    league_avg_xG = float(strengths["league_avg_xG"].iloc[0])

    lambda_home = home_s["attack_rate"] * away_s["defense_rate"] * league_avg_xG * home_advantage_factor
    lambda_away = away_s["attack_rate"] * home_s["defense_rate"] * league_avg_xG

    p = (
        poisson.pmf(home_goals, lambda_home)
        * poisson.pmf(away_goals, lambda_away)
        * tau_dc(home_goals, away_goals, lambda_home, lambda_away, rho)
    )
    return max(float(p), 1e-10)


# ---------------------------------------------------------------------------
# ★ 改善 4-1: Ranked Probability Score
# ---------------------------------------------------------------------------

def ranked_probability_score(predicted_probs, actual_outcome_idx):
    """
    Ranked Probability Score (RPS) を計算する。
    実装: mean((cumulative_pred - cumulative_actual)^2), 除数 n=3

    Parameters:
        predicted_probs   : [P(ホーム勝), P(引き分け), P(アウェイ勝)]  合計 ≈ 1
        actual_outcome_idx: 0=ホーム勝利, 1=引き分け, 2=アウェイ勝利

    Returns:
        RPS (float):
            0.000 = 完璧な予測
            0.185 ≈ 無作為予測 (1/3, 1/3, 1/3) — 目標はこれを下回ること
            0.667 = 最悪な予測 (外れ方向に100%)
    """
    n = len(predicted_probs)
    cumulative_pred   = np.cumsum(predicted_probs)
    cumulative_actual = np.zeros(n)
    cumulative_actual[actual_outcome_idx:] = 1.0
    return float(np.mean((cumulative_pred - cumulative_actual) ** 2))
