import argparse
import logging
import pandas as pd
import numpy as np
from datetime import datetime
import os
import j_league_lib as lib

logger = logging.getLogger(__name__)


def main():
    """メイン実行関数"""
    lib.setup_logging()

    parser = argparse.ArgumentParser()
    parser.add_argument("--league", default="j1", choices=["j1", "j2", "j3"])
    args = parser.parse_args()

    config = lib.load_config(league=args.league)
    if not config:
        return

    # ★ CSV (真実の源泉) から読み込む — ネットワーク不要 (リーグ別)
    df_wide = lib.load_and_preprocess_data(config=config)
    if df_wide is None:
        return

    # ★ 改善 1-4: 乗算型ホームアドバンテージ
    home_adv_factor = lib.calculate_home_advantage_factor(df_wide)
    team_strengths  = lib.calculate_team_strengths(df_wide)

    logger.info("--- 複数試合スコア確率予測 (Dixon-Coles 補正) ---")
    logger.info("Home Advantage Factor = x%.3f", home_adv_factor)
    logger.info("Dixon-Coles ρ = %s  (負=低スコア補正が有効)", lib.DIXON_COLES_RHO)

    # match_list.txt の読み込み (リーグ別)
    match_list_file = config.get("match_list_file", lib.MATCH_LIST_FILE)
    try:
        with open(match_list_file, "r", encoding="utf-8") as f:
            match_list = [line.strip().split(",") for line in f if line.strip()]
    except FileNotFoundError:
        logger.error("'%s' が見つかりません", match_list_file)
        return

    today_str   = datetime.now().strftime("%Y/%m/%d")
    all_results = []

    for match in match_list:
        if len(match) < 2:
            continue
        home_team = match[0].strip()
        away_team = match[1].strip()

        # ★ predict_match_score が score_matrix を返すため重複計算を廃止
        score_matrix, summary = lib.predict_match_score(
            home_team, away_team, team_strengths, home_adv_factor, lib.DIXON_COLES_RHO
        )

        if score_matrix is None:
            logger.error("チーム名が見つかりません: '%s' or '%s'", home_team, away_team)
            continue

        lambda_home = summary["home_xg"]
        lambda_away = summary["away_xg"]

        # score_matrix から直接トップ3スコアを取得 (★ 旧: 重複した DC 計算を廃止)
        max_show    = min(score_matrix.shape[0], 7)
        score_probs = [
            (f"{h}-{a}", float(score_matrix[h, a]))
            for h in range(max_show)
            for a in range(max_show)
        ]
        score_probs.sort(key=lambda x: x[1], reverse=True)
        top_3      = score_probs[:3]
        score_desc = ", ".join(f"{s}({p:.1%})" for s, p in top_3)

        logger.info(
            "%s vs %s | xG: %.2f-%.2f | H:%s D:%s A:%s | Top: %s",
            home_team, away_team, lambda_home, lambda_away,
            f"{summary['home_win_prob']:.0%}",
            f"{summary['draw_prob']:.0%}",
            f"{summary['away_win_prob']:.0%}",
            score_desc,
        )

        all_results.append({
            "Prediction Date": today_str,       # ★ 追加: evaluate_predictions.py で使用
            "Home":            home_team,
            "Away":            away_team,
            "H Win%":          f"{summary['home_win_prob']:.1%}",
            "Draw%":           f"{summary['draw_prob']:.1%}",
            "A Win%":          f"{summary['away_win_prob']:.1%}",
            "Home xG":         round(lambda_home, 2),
            "Away xG":         round(lambda_away, 2),
            "Likely Scores":   score_desc,
        })

    if all_results:
        results_df   = pd.DataFrame(all_results)
        target_sheet = lib.get_sheet_name(config, "match_probs")
        lib.upload_to_spreadsheet(results_df, config, target_sheet=target_sheet)
        logger.info("予測結果を '%s' にアップロード", target_sheet)

        # ローカル保存 (evaluate_predictions.py が照合に使用、リーグ別ファイル)
        os.makedirs("./output", exist_ok=True)
        pred_csv = f"./output/latest_match_probs_{args.league}.csv"
        results_df.to_csv(pred_csv, index=False, encoding="utf-8-sig")
        logger.info("%s に保存", pred_csv)


if __name__ == "__main__":
    main()
