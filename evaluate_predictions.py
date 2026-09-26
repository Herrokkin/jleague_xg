"""
evaluate_predictions.py
=======================
前回の予測 (2026-27_MatchProbs シート) と実際の試合結果 (2026-27_Result) を照合し、
Ranked Probability Score (RPS) を計算して 2026-27_ModelEvaluation に追記する。

パイプラインにおける実行位置:
  1. scraper.py              → 2026-27_Result に昨日の結果を追記
  2. evaluate_predictions.py  ← ここ: 前回予測と実績を照合して RPS を記録
  3. scraper.py --upcoming   → 次節の対戦カードを更新
  4. predict_standings.py
  5. predict_match_probs.py  → 2026-27_MatchProbs を今節の予測で上書き
"""

import argparse
import logging
import pandas as pd
import numpy as np
import os
from datetime import datetime
import j_league_lib as lib

logger = logging.getLogger(__name__)


def determine_actual_outcome(home_g, away_g):
    """試合結果を RPS 用のインデックスに変換する (0=H勝, 1=分, 2=A勝)"""
    if   home_g > away_g: return 0
    elif home_g < away_g: return 2
    else:                 return 1


def parse_pct(s):
    """'62.3%' → 0.623 に変換する (パース失敗時は None)"""
    try:
        return float(str(s).replace("%", "").strip()) / 100
    except (ValueError, TypeError):
        return None


def main():
    """前回予測の RPS を計算し、評価シートに追記する"""
    lib.setup_logging()

    parser = argparse.ArgumentParser()
    parser.add_argument("--league", default="j1", choices=["j1", "j2", "j3"])
    args = parser.parse_args()

    config = lib.load_config(league=args.league)
    if not config:
        return

    # ------------------------------------------------------------------
    # 1. 前回の予測を読み込む (output/latest_match_probs_<league>.csv)
    # ------------------------------------------------------------------
    logger.info("前回の予測データを読み込み中...")
    pred_csv = f"./output/latest_match_probs_{args.league}.csv"
    if not os.path.exists(pred_csv):
        logger.info("前回の予測データがありません。スキップします。")
        return
    try:
        pred_raw = pd.read_csv(pred_csv, encoding='utf-8-sig')
    except Exception as e:
        logger.error("予測 CSV 読み込み失敗: %s", e)
        return
    if pred_raw.empty:
        logger.info("前回の予測データが空です。スキップします。")
        return

    # ------------------------------------------------------------------
    # 2. 最新の試合結果を読み込む (data/results.csv)
    # ------------------------------------------------------------------
    logger.info("試合結果データを読み込み中...")
    result_wide = lib.load_and_preprocess_data(config=config)
    if result_wide is None:
        logger.warning("試合結果 CSV が見つかりません。スキップします。")
        return

    # ホーム行のみ残す (G=ホーム得点, GA=アウェイ得点)
    result_home = result_wide[result_wide["Home or Away"] == "H"].copy()

    # ------------------------------------------------------------------
    # 3. 予測と実績のマッチング
    # ------------------------------------------------------------------
    eval_rows = []
    matched   = 0
    skipped   = 0

    for _, pred in pred_raw.iterrows():
        home_team = str(pred.get("Home", "")).strip()
        away_team = str(pred.get("Away", "")).strip()
        if not home_team or not away_team:
            continue

        h_prob = parse_pct(pred.get("H Win%"))
        d_prob = parse_pct(pred.get("Draw%"))
        a_prob = parse_pct(pred.get("A Win%"))
        if None in (h_prob, d_prob, a_prob):
            skipped += 1
            continue

        # ホームチームで試合を検索
        cands = result_home[result_home["Team"] == home_team]
        if cands.empty:
            skipped += 1
            continue

        # 対応するアウェイチームが同日に存在するか確認
        matched_row = None
        for _, r in cands.iterrows():
            away_check = result_wide[
                (result_wide["Match Date"] == r["Match Date"])
                & (result_wide["Home or Away"] == "A")
                & (result_wide["Team"] == away_team)
            ]
            if not away_check.empty:
                matched_row = r
                break

        if matched_row is None:
            skipped += 1
            continue

        actual_idx = determine_actual_outcome(matched_row["G"], matched_row["GA"])
        rps        = lib.ranked_probability_score([h_prob, d_prob, a_prob], actual_idx)
        outcomes   = ["H Win", "Draw", "A Win"]

        eval_rows.append([
            str(matched_row["Match Date"].date()),
            home_team,
            away_team,
            f"{h_prob:.1%}",
            f"{d_prob:.1%}",
            f"{a_prob:.1%}",
            outcomes[actual_idx],
            f"{rps:.4f}",
            str(pred.get("Prediction Date", "")),
        ])
        matched += 1

    # ------------------------------------------------------------------
    # 4. 評価結果のアップロード
    # ------------------------------------------------------------------
    if not eval_rows:
        logger.info("照合できる試合がありませんでした (skipped=%d)", skipped)
        return

    avg_rps = np.mean([float(r[7]) for r in eval_rows])
    logger.info("%d 試合を照合。平均 RPS = %.4f  (目標: <0.20 | 無作為≈0.333 | 完璧=0.0)", matched, avg_rps)

    eval_sheet = lib.get_sheet_name(config, "model_evaluation")

    # ヘッダー付き追記 (シートが空の場合もヘッダーが入る)
    header = [[
        "Match Date", "Home", "Away",
        "Pred H%", "Pred D%", "Pred A%",
        "Actual", "RPS", "Prediction Date",
    ]]
    # 初回のみヘッダーを書く: 既存データの有無を確認
    existing_eval = lib.read_from_spreadsheet(config, sheet_key="model_evaluation")
    if existing_eval is None or existing_eval.empty:
        lib.append_to_spreadsheet(header + eval_rows, config, target_sheet=eval_sheet)
    else:
        lib.append_to_spreadsheet(eval_rows, config, target_sheet=eval_sheet)

    print(f"[EVAL] 評価結果を '{eval_sheet}' に追記しました。")


if __name__ == "__main__":
    main()
