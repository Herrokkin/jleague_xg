"""
optimize_rho.py
===============
Dixon-Coles 補正係数 ρ (rho) を対数尤度最大化によりバックテストで最適化する。

使用方法:
    cd 20_prediction
    ../venv/bin/python optimize_rho.py

出力:
    - 各 ρ 値の対数尤度を標準出力に表示
    - 最適 ρ を表示 (この値を j_league_lib.py の DIXON_COLES_RHO に反映する)

注意:
    - データが少ない場合 (< 50 試合) は信頼性が低い
    - ρ の理論的な範囲: max(-1/(λ*μ), -1) < ρ < 1
    - サッカーデータでは一般的に ρ < 0 (低スコア試合の過剰発生を捉える)
"""

import pandas as pd
import numpy as np
import j_league_lib as lib


def optimize_rho():
    print("--- Dixon-Coles Rho 最適化 ---")

    # データを読み込む (Google Sheets から)
    config = lib.load_config()
    if not config:
        print("Error: config not found.")
        return None

    # ★ CSV (真実の源泉) から読み込む
    df_wide = lib.load_and_preprocess_data()
    if df_wide is None:
        print("Error: data/results.csv が見つかりません。先に scraper.py を実行してください。")
        return None

    df_wide = df_wide.sort_values("Match Date")
    dates   = sorted(df_wide["Match Date"].unique())

    print(f"総試合数 (チーム-試合行): {len(df_wide)}")
    print(f"対象期間: {dates[0].date()} ～ {dates[-1].date()}")

    rho_values = np.arange(-0.30, 0.31, 0.01)
    results    = []

    for rho in rho_values:
        log_likelihood = 0.0
        match_count    = 0

        for i, date in enumerate(dates):
            # 最初の5節分はモデル学習に十分なデータがないためスキップ
            if i < 5:
                continue

            current_matches  = df_wide[df_wide["Match Date"] == date]
            historical_data  = df_wide[df_wide["Match Date"] < date]

            if len(historical_data) < 20:
                continue

            # ★ 改善 1-4: 乗算型ホームアドバンテージを使用
            home_adv_factor = lib.calculate_home_advantage_factor(historical_data)
            # ★ 改善 1-2, 1-3: 時間減衰 + 縮小推定によるチーム強度計算
            strengths = lib.calculate_team_strengths(historical_data)

            # ホーム行のみ処理 (1試合を2回カウントしないため)
            home_matches = current_matches[current_matches["Home or Away"] == "H"]

            for _, h_row in home_matches.iterrows():
                home_team = h_row["Team"]

                # 対戦相手 (アウェイ) を G/GA + xG/xGA でマッチング
                away_cands = current_matches[
                    (current_matches["Home or Away"] == "A")
                    & (current_matches["G"].round(2)   == round(float(h_row["GA"]), 2))
                    & (current_matches["GA"].round(2)  == round(float(h_row["G"]),  2))
                    & (current_matches["xG"].round(2)  == round(float(h_row["xGA"]),2))
                    & (current_matches["xGA"].round(2) == round(float(h_row["xG"]), 2))
                ]
                if away_cands.empty:
                    continue

                away_team         = away_cands.iloc[0]["Team"]
                actual_home_goals = int(h_row["G"])
                actual_away_goals = int(h_row["GA"])

                # ★ 改善 4-1: calculate_match_probability が定義済みになった
                prob = lib.calculate_match_probability(
                    home_team, away_team, strengths,
                    home_adv_factor, rho,
                    actual_home_goals, actual_away_goals,
                )
                log_likelihood += np.log(prob)
                match_count    += 1

        print(f"ρ={rho:+.2f}  LogLikelihood={log_likelihood:.2f}  Matches={match_count}")
        results.append({"rho": rho, "log_likelihood": log_likelihood, "matches": match_count})

    if not results:
        print("評価できる試合がありませんでした。")
        return None

    best = max(results, key=lambda x: x["log_likelihood"])
    print(f"\n★ 最適 ρ = {best['rho']:+.2f}  (LogLikelihood={best['log_likelihood']:.2f})")
    print(f"  → j_league_lib.py の DIXON_COLES_RHO をこの値に更新してください。")
    print(f"  → 理論的に ρ < 0 が正しい。正の値が出た場合はデータを再確認してください。")

    return best["rho"]


if __name__ == "__main__":
    optimize_rho()
