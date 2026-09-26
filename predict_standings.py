import argparse
import logging
import pandas as pd
import numpy as np
from itertools import permutations
from datetime import datetime
import os
import j_league_lib as lib

logger = logging.getLogger(__name__)

# --- Global Settings ---
NUM_SIMULATIONS = 10_000


def determine_remaining_schedule(df_wide, teams=None):
    """
    実績データから未消化の対戦カードを特定する。

    ★ 改善 2-4: G/GA に加えて xG/xGA でも対戦ペアを絞り込む。
    同一スコアの試合が同日に複数ある場合 (例: 2-1 が同日2試合) の
    誤マッチングを防止する。

    teams: 現シーズンの全チーム一覧。未指定時は df_wide から推測する(後方互換)が、
    シーズン開幕直後で一部チームがまだ df_wide に出現していない場合、
    そのチームが残り試合シミュレーションから欠落するため config["team_mapping"]
    由来の一覧を明示的に渡すことを推奨する。
    """
    if teams is None:
        teams = sorted(df_wide["Team"].unique())
    all_possible_matches = set(permutations(teams, 2))

    played_matches = set()
    for date, group in df_wide.groupby("Match Date"):
        home_groups = group[group["Home or Away"] == "H"]
        away_groups = group[group["Home or Away"] == "A"]

        for _, h_row in home_groups.iterrows():
            # ★ G/GA + xG/xGA の4条件でマッチング (誤ペアリングを防止)
            cond = (
                (away_groups["GA"] == h_row["G"])
                & (away_groups["G"]  == h_row["GA"])
                & (away_groups["xGA"].round(2) == round(float(h_row["xG"]),  2))
                & (away_groups["xG"].round(2)  == round(float(h_row["xGA"]), 2))
            )
            opponent = away_groups[cond]
            if not opponent.empty:
                played_matches.add((h_row["Team"], opponent["Team"].iloc[0]))

    return [m for m in all_possible_matches if m not in played_matches]


def calculate_current_standings(df, all_teams=None):
    """
    現在の順位表を計算する。

    all_teams: 現シーズンの全チーム一覧。指定時、シーズン開幕直後などでまだ
    1試合も消化していないチームも Played=0 の行として補完する
    (未指定時は df に登場したチームのみの旧来動作)。
    """
    rows = []
    seen = set()
    for team, group in df.groupby("Team"):
        seen.add(team)
        played = len(group)
        points = group["Points"].sum()
        gf     = group["G"].sum()
        ga     = group["GA"].sum()
        rows.append({
            "Team": team, "Played": played, "Points": points,
            "GF": gf, "GA": ga, "GD": gf - ga,
        })
    for team in (all_teams or []):
        if team not in seen:
            rows.append({"Team": team, "Played": 0, "Points": 0, "GF": 0, "GA": 0, "GD": 0})
    return pd.DataFrame(rows)


def run_simulation_with_schedule(strengths, remaining_schedule, home_advantage_factor, num_simulations):
    """
    残り日程に基づいてモンテカルロシミュレーションを実行する。

    Dixon-Coles τ 補正を適用したスコア行列から np.random.choice でサンプリングする。
    predict_match_probs.py との一貫性を保ち、0-0・1-1 の低スコア補正が有効になる。
    全試合の乱数を事前一括生成（ベクトル化）することで実行速度も向上する。
    """
    teams     = list(strengths.index.unique())
    team_idx  = {t: i for i, t in enumerate(teams)}
    n_teams   = len(teams)
    n_matches = len(remaining_schedule)
    max_goals = 10
    league_avg_xG = float(strengths["league_avg_xG"].iloc[0])

    # --- スコア行列の事前計算 + 全シミュレーション分のサンプル一括生成 ---
    # shape: (n_matches, num_simulations)
    all_home_goals = np.empty((n_matches, num_simulations), dtype=np.int32)
    all_away_goals = np.empty((n_matches, num_simulations), dtype=np.int32)

    for mi, (home_team, away_team) in enumerate(remaining_schedule):
        score_matrix, _ = lib.predict_match_score(
            home_team, away_team, strengths, home_advantage_factor, lib.DIXON_COLES_RHO
        )
        if score_matrix is not None:
            flat = score_matrix.flatten()
            flat = np.clip(flat, 0.0, None)
            s = flat.sum()
            if s > 0:
                flat /= s
            idx = np.random.choice(max_goals * max_goals, size=num_simulations, p=flat)
            all_home_goals[mi] = idx // max_goals
            all_away_goals[mi] = idx %  max_goals
        else:
            all_home_goals[mi] = np.minimum(
                np.random.poisson(league_avg_xG * home_advantage_factor, num_simulations), 9
            )
            all_away_goals[mi] = np.minimum(
                np.random.poisson(league_avg_xG, num_simulations), 9
            )

    # --- 結果の集計（ベクトル化）---
    sim_pts = np.zeros((num_simulations, n_teams), dtype=np.int32)
    sim_gf  = np.zeros((num_simulations, n_teams), dtype=np.int32)
    sim_ga  = np.zeros((num_simulations, n_teams), dtype=np.int32)

    for mi, (home_team, away_team) in enumerate(remaining_schedule):
        if home_team not in team_idx or away_team not in team_idx:
            continue
        hi = team_idx[home_team]
        ai = team_idx[away_team]
        hg = all_home_goals[mi]
        ag = all_away_goals[mi]

        sim_gf[:, hi] += hg;  sim_ga[:, hi] += ag
        sim_gf[:, ai] += ag;  sim_ga[:, ai] += hg

        sim_pts[:, hi] += np.where(hg > ag, 3, np.where(hg == ag, 1, 0))
        sim_pts[:, ai] += np.where(ag > hg, 3, np.where(ag == hg, 1, 0))

    sim_results = {
        team: {
            "points": sim_pts[:, team_idx[team]].tolist(),
            "gf":     sim_gf[:,  team_idx[team]].tolist(),
            "ga":     sim_ga[:,  team_idx[team]].tolist(),
        }
        for team in teams
    }
    return sim_results


def calculate_rank_probabilities(sim_results, num_simulations, n_teams, current_standings=None):
    """
    各チームが各順位に入る確率を算出する。

    J1 公式タイブレーク基準（勝ち点 → 得失点差 → 総得点）に従ってソートする。
    current_standings を渡すことで現在の GF/GA を累計値に加算する。
    """
    teams = list(sim_results.keys())

    # 現在の成績を基準値として準備（タイブレーク用）
    cur_pts: dict[str, int] = {}
    cur_gf:  dict[str, int] = {}
    cur_ga:  dict[str, int] = {}
    if current_standings is not None:
        for _, row in current_standings.iterrows():
            t = row["Team"]
            cur_pts[t] = int(row["Points"])
            cur_gf[t]  = int(row["GF"])
            cur_ga[t]  = int(row["GA"])

    rank_counts = {team: [0] * n_teams for team in teams}

    for i in range(num_simulations):
        sim_data = [
            (
                t,
                sim_results[t]["points"][i] + cur_pts.get(t, 0),
                (sim_results[t]["gf"][i] + cur_gf.get(t, 0))
                - (sim_results[t]["ga"][i] + cur_ga.get(t, 0)),   # GD
                sim_results[t]["gf"][i] + cur_gf.get(t, 0),       # 総得点
            )
            for t in teams
        ]
        ranked = sorted(sim_data, key=lambda x: (x[1], x[2], x[3]), reverse=True)
        for rank, (team, *_) in enumerate(ranked):
            rank_counts[team][rank] += 1

    probs = []
    for team in teams:
        c = rank_counts[team]
        probs.append({
            "Team":          team,
            "P(Champion)":   f"{c[0] / num_simulations:.1%}",
            "P(ACL Top3)":   f"{sum(c[:3]) / num_simulations:.1%}",
            "P(Relegation)": f"{sum(c[n_teams-3:]) / num_simulations:.1%}",
        })
    return pd.DataFrame(probs)


def create_final_table(standings, sim_results, team_strengths):
    """最終予測テーブルを作成する"""
    avg_sim = [
        {"Team": t, "sim_pts": np.mean(r["points"])}
        for t, r in sim_results.items()
    ]
    df_sim   = pd.DataFrame(avg_sim)
    final_df = pd.merge(standings, df_sim, on="Team")
    final_df = pd.merge(final_df, team_strengths, on="Team")

    out = pd.DataFrame()
    out["Team"]    = final_df["Team"]
    out["xPoints"] = (final_df["Points"] + final_df["sim_pts"]).round(1)
    out["Points"]  = final_df["Points"]
    out["Played"]  = final_df["Played"]
    # シーズン開幕直後は Played=0 のチームが存在しうるため、0除算によるNaNを0に丸める
    # (NaN のまま Sheets へ渡すと JSON シリアライズが壊れる)
    out["Goals/G"] = (final_df["GF"] / final_df["Played"]).replace([np.inf, -np.inf], 0).fillna(0).round(2)
    out["xG/G"]    = final_df["adjusted_pred_xG"].round(2)
    out["GA/G"]    = (final_df["GA"] / final_df["Played"]).replace([np.inf, -np.inf], 0).fillna(0).round(2)
    out["xGA/G"]   = final_df["adjusted_pred_xGA"].round(2)

    return out.sort_values("xPoints", ascending=False).reset_index(drop=True)


def main():
    """メイン実行関数"""
    lib.setup_logging()

    parser = argparse.ArgumentParser()
    parser.add_argument("--league", default="j1", choices=["j1", "j2", "j3"])
    args = parser.parse_args()

    config = lib.load_config(league=args.league)
    if not config:
        logger.error("Config not found")
        return

    n_teams  = config.get("teams_count", 20)
    teams    = sorted(config["team_mapping"].values())

    # ★ CSV (真実の源泉) から読み込む (リーグ別)
    df_wide = lib.load_and_preprocess_data(config=config)
    if df_wide is None:
        logger.error("Could not load data from CSV")
        return

    df_wide["Points"] = df_wide.apply(
        lambda r: 3 if r["G"] > r["GA"] else (1 if r["G"] == r["GA"] else 0), axis=1
    )

    # 秋春制移行(2026/27シーズン〜)に伴い、現在順位・残り試合は新シーズン開始日
    # (config["season_start_date"])以降のデータのみを対象にする。
    # チーム強度・ホームアドバンテージは時間減衰込みの推定のため全履歴のまま使う。
    season_start_date = config.get("season_start_date")
    if season_start_date:
        df_wide_current = df_wide[df_wide["Match Date"] >= pd.Timestamp(season_start_date)]
    else:
        df_wide_current = df_wide

    # ★ 改善 1-4: 乗算型ホームアドバンテージ
    home_adv_factor = lib.calculate_home_advantage_factor(df_wide)
    # ★ 改善 1-2, 1-3: 時間減衰 + 縮小推定によるチーム強度計算
    team_strengths      = lib.calculate_team_strengths(df_wide)
    current_standings   = calculate_current_standings(df_wide_current, all_teams=teams)
    remaining_schedule  = determine_remaining_schedule(df_wide_current, teams=teams)

    print(f"--- {args.league.upper()} League Standing Predictions ({datetime.now().strftime('%Y/%m/%d')}) ---")
    print(f"INFO: 残り試合数 = {len(remaining_schedule)}")
    print(f"INFO: Home Advantage Factor = x{home_adv_factor:.3f}")

    sim_results = run_simulation_with_schedule(
        team_strengths, remaining_schedule, home_adv_factor, NUM_SIMULATIONS
    )

    final_df   = create_final_table(current_standings, sim_results, team_strengths)
    rank_probs = calculate_rank_probabilities(sim_results, NUM_SIMULATIONS, n_teams, current_standings)

    # ローカル CSV に保存
    output_dir = "./output"
    os.makedirs(output_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    final_df.to_csv(  os.path.join(output_dir, f"standings_{args.league}_{ts}.csv"),  index=False, encoding="utf-8-sig")
    rank_probs.to_csv(os.path.join(output_dir, f"rank_probs_{args.league}_{ts}.csv"), index=False, encoding="utf-8-sig")

    print("\n[Standings Forecast]")
    # 順位表と確率をマージして一つのシートに統合
    merged_df = pd.merge(final_df, rank_probs, on="Team")

    print(f"\n--- {args.league.upper()} League Standing Predictions (Merged) ---")
    print(merged_df.to_string(index=False))

    # Spreadsheet へアップロード
    standings_sheet = lib.get_sheet_name(config, "expected_standings")
    lib.upload_to_spreadsheet(merged_df, config, target_sheet=standings_sheet)


if __name__ == "__main__":
    main()
