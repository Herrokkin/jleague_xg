"""
backtest_compare.py
====================
Walk-forward cross-validation で旧モデル vs 新モデルの RPS を比較する。

旧モデル: finishing_factor (G/xG) をチーム強度に乗算
新モデル: finishing_factor を除去（本日の変更後）

各試合日 D に対して「D 以前のデータで訓練 → D の全試合を予測 → RPS 計算」
を繰り返す。2026/02/06 以降の全試合が対象。
"""

import pandas as pd
import numpy as np
from scipy.stats import poisson
import j_league_lib as lib


# ---------------------------------------------------------------------------
# 旧モデル: finishing_factor あり (変更前の calculate_team_strengths を再現)
# ---------------------------------------------------------------------------

def _calculate_team_strengths_old(df):
    df = df.copy().sort_values("Match Date", ascending=True)
    latest_date   = df["Match Date"].max()
    df["days_ago"]    = (latest_date - df["Match Date"]).dt.days
    df["time_weight"] = np.exp(-np.log(2) * df["days_ago"] / lib.HALF_LIFE_DAYS)

    league_avg_xG  = float(df["xG"].mean())
    league_avg_xGA = float(df["xGA"].mean())

    def _wmean(g, col):
        wt = g["time_weight"].sum()
        return float((g[col] * g["time_weight"]).sum() / wt) if wt > 0 else 0.0

    team_agg = (
        df.groupby("Team")
        .apply(lambda g: pd.Series({
            "n":            len(g),
            "weighted_xG":  _wmean(g, "xG"),
            "weighted_xGA": _wmean(g, "xGA"),
        }))
        .reset_index()
    )
    n = team_agg["n"]
    team_agg["shrunk_xG"]  = (team_agg["weighted_xG"]  * n + league_avg_xG  * lib.SHRINKAGE_PRIOR_GAMES) / (n + lib.SHRINKAGE_PRIOR_GAMES)
    team_agg["shrunk_xGA"] = (team_agg["weighted_xGA"] * n + league_avg_xGA * lib.SHRINKAGE_PRIOR_GAMES) / (n + lib.SHRINKAGE_PRIOR_GAMES)

    season_stats = df.groupby("Team")[["G", "GA", "xG", "xGA"]].mean()
    season_stats["finishing_factor"]   = season_stats["G"]  / season_stats["xG"].replace(0, 1)
    season_stats["goalkeeping_factor"] = season_stats["GA"] / season_stats["xGA"].replace(0, 1)

    ts = team_agg.set_index("Team").merge(
        season_stats[["finishing_factor", "goalkeeping_factor"]], on="Team", how="left"
    )
    ts.fillna(1.0, inplace=True)

    ts["adjusted_pred_xG"]  = ts["shrunk_xG"]  * ts["finishing_factor"]
    ts["adjusted_pred_xGA"] = ts["shrunk_xGA"] * ts["goalkeeping_factor"]

    avg_finishing          = df["G"].sum() / max(df["xG"].sum(), 0.01)
    adjusted_league_avg_xG = league_avg_xG * avg_finishing

    ts["attack_rate"]   = ts["adjusted_pred_xG"]  / max(adjusted_league_avg_xG, 0.01)
    ts["defense_rate"]  = ts["adjusted_pred_xGA"] / max(adjusted_league_avg_xG, 0.01)
    ts["league_avg_xG"] = adjusted_league_avg_xG
    return ts


# ---------------------------------------------------------------------------
# 試合ペアの抽出
# ---------------------------------------------------------------------------

def _find_match_pairs(df_day: pd.DataFrame) -> list[tuple]:
    """
    1 日分の wide DataFrame から (home_team, away_team, actual_outcome_idx) を返す。
    actual_outcome_idx: 0=H勝, 1=引き分け, 2=A勝
    """
    home = df_day[df_day["Home or Away"] == "H"]
    away = df_day[df_day["Home or Away"] == "A"]
    pairs = []
    for _, h in home.iterrows():
        cond = (
            (away["GA"].round(2) == round(float(h["G"]),  2)) &
            (away["G"].round(2)  == round(float(h["GA"]), 2)) &
            (away["xGA"].round(2) == round(float(h["xG"]),  2)) &
            (away["xG"].round(2)  == round(float(h["xGA"]), 2))
        )
        match = away[cond]
        if match.empty:
            # xG 条件を外してスコアのみで再試行
            cond2 = (
                (away["GA"] == h["G"]) &
                (away["G"]  == h["GA"])
            )
            match = away[cond2]
        if not match.empty:
            away_team = match.iloc[0]["Team"]
            hg, ag = float(h["G"]), float(h["GA"])
            outcome = 0 if hg > ag else (1 if hg == ag else 2)
            pairs.append((h["Team"], away_team, outcome))
    return pairs


# ---------------------------------------------------------------------------
# メイン: Walk-forward バックテスト
# ---------------------------------------------------------------------------

def run_backtest():
    df_wide = lib.load_and_preprocess_data()
    if df_wide is None:
        print("[ERROR] data/results.csv が読み込めません。")
        return

    df_wide["Points"] = df_wide.apply(
        lambda r: 3 if r["G"] > r["GA"] else (1 if r["G"] == r["GA"] else 0), axis=1
    )

    dates = sorted(df_wide["Match Date"].unique())
    print(f"対象試合日: {len(dates)} 日  ({str(dates[0])[:10]} 〜 {str(dates[-1])[:10]})")

    rows = []

    for i, test_date in enumerate(dates):
        df_train = df_wide[df_wide["Match Date"] < test_date]
        df_test  = df_wide[df_wide["Match Date"] == test_date]

        if df_train.empty:
            continue  # 初日はスキップ（訓練データなし）

        pairs = _find_match_pairs(df_test)
        if not pairs:
            continue

        home_adv = lib.calculate_home_advantage_factor(df_train)

        try:
            strengths_old = _calculate_team_strengths_old(df_train)
            strengths_new = lib.calculate_team_strengths(df_train)
        except Exception as e:
            print(f"[WARN] {str(test_date)[:10]}: 強度計算失敗 ({e}), スキップ")
            continue

        for home_team, away_team, actual_idx in pairs:
            _, summary_old = lib.predict_match_score(
                home_team, away_team, strengths_old, home_adv, lib.DIXON_COLES_RHO
            )
            _, summary_new = lib.predict_match_score(
                home_team, away_team, strengths_new, home_adv, lib.DIXON_COLES_RHO
            )

            probs_old = [summary_old["home_win_prob"], summary_old["draw_prob"], summary_old["away_win_prob"]]
            probs_new = [summary_new["home_win_prob"], summary_new["draw_prob"], summary_new["away_win_prob"]]

            if sum(probs_old) < 0.01 or sum(probs_new) < 0.01:
                continue  # チームデータ不足でスキップ

            rps_old = lib.ranked_probability_score(probs_old, actual_idx)
            rps_new = lib.ranked_probability_score(probs_new, actual_idx)

            outcomes = ["H勝", "分", "A勝"]
            rows.append({
                "Date":      str(test_date)[:10],
                "Match":     f"{home_team.split('_',1)[-1]} vs {away_team.split('_',1)[-1]}",
                "Actual":    outcomes[actual_idx],
                "H%_old":    f"{probs_old[0]:.1%}",
                "D%_old":    f"{probs_old[1]:.1%}",
                "A%_old":    f"{probs_old[2]:.1%}",
                "H%_new":    f"{probs_new[0]:.1%}",
                "D%_new":    f"{probs_new[1]:.1%}",
                "A%_new":    f"{probs_new[2]:.1%}",
                "RPS_old":   round(rps_old, 4),
                "RPS_new":   round(rps_new, 4),
                "delta_RPS": round(rps_old - rps_new, 4),  # 正 = 新モデルが改善
            })

    if not rows:
        print("[ERROR] 評価できる試合がありませんでした。")
        return

    df = pd.DataFrame(rows)

    # --- 全体集計 ---
    n          = len(df)
    avg_old    = df["RPS_old"].mean()
    avg_new    = df["RPS_new"].mean()
    delta      = avg_old - avg_new
    improved   = (df["delta_RPS"] > 0).sum()
    worsened   = (df["delta_RPS"] < 0).sum()
    unchanged  = (df["delta_RPS"] == 0).sum()

    print("\n" + "=" * 60)
    print(f"  Walk-forward バックテスト結果 ({n} 試合)")
    print("=" * 60)
    print(f"  旧モデル  平均 RPS : {avg_old:.4f}")
    print(f"  新モデル  平均 RPS : {avg_new:.4f}")
    print(f"  改善幅 (old - new) : {delta:+.4f}  ", end="")
    if delta > 0:
        pct = delta / avg_old * 100
        print(f"✅ +{pct:.1f}% 改善")
    elif delta < 0:
        print(f"⚠️  悪化")
    else:
        print("変化なし")
    print(f"  試合別: 改善 {improved} / 同等 {unchanged} / 悪化 {worsened}")

    # --- 日別集計 ---
    print("\n--- 日別 平均 RPS ---")
    day_grp = df.groupby("Date")[["RPS_old", "RPS_new"]].mean().round(4)
    day_grp["delta"] = (day_grp["RPS_old"] - day_grp["RPS_new"]).round(4)
    day_grp["判定"] = day_grp["delta"].apply(lambda x: "✅改善" if x > 0.001 else ("⚠️悪化" if x < -0.001 else "→同等"))
    print(day_grp.to_string())

    # --- 試合別詳細（delta_RPS 上位 / 下位 5 件）---
    print("\n--- 最も改善した試合 Top 5 ---")
    print(df.nlargest(5, "delta_RPS")[["Date","Match","Actual","RPS_old","RPS_new","delta_RPS"]].to_string(index=False))
    print("\n--- 最も悪化した試合 Top 5 ---")
    print(df.nsmallest(5, "delta_RPS")[["Date","Match","Actual","RPS_old","RPS_new","delta_RPS"]].to_string(index=False))

    df.to_csv("output/backtest_compare.csv", index=False, encoding="utf-8-sig")
    print("\n詳細を output/backtest_compare.csv に保存しました。")


if __name__ == "__main__":
    run_backtest()
