/**
 * J.League xG Dashboard 2026/27 - GAS Backend
 * J1/J2/J3 対応 (リーグ別シート切替)
 */

const LEAGUES = ["j1", "j2", "j3"];
const DEFAULT_LEAGUE = "j1";

// リーグ別シート名。J1 は既存運用との後方互換のため無印シート名のまま。
const LEAGUE_CONFIG = {
  j1: {
    LABEL: "J1",
    DASHBOARD_SHEET: "2026-27_Dashboard",
    RESULT_SHEET: "2026-27_Result",
    STANDINGS_SHEET: "2026-27_ExpectedStandings",
    MATCH_PROB_SHEET: "2026-27_MatchProbs",
    MODEL_EVAL_SHEET: "2026-27_ModelEvaluation"
  },
  j2: {
    LABEL: "J2",
    DASHBOARD_SHEET: "2026-27_J2_Dashboard",
    RESULT_SHEET: "2026-27_J2_Result",
    STANDINGS_SHEET: "2026-27_J2_ExpectedStandings",
    MATCH_PROB_SHEET: "2026-27_J2_MatchProbs",
    MODEL_EVAL_SHEET: "2026-27_J2_ModelEvaluation"
  },
  j3: {
    LABEL: "J3",
    DASHBOARD_SHEET: "2026-27_J3_Dashboard",
    RESULT_SHEET: "2026-27_J3_Result",
    STANDINGS_SHEET: "2026-27_J3_ExpectedStandings",
    MATCH_PROB_SHEET: "2026-27_J3_MatchProbs",
    MODEL_EVAL_SHEET: "2026-27_J3_ModelEvaluation"
  }
};

/**
 * league 文字列 ("j1"|"j2"|"j3") を検証し、対応する CONFIG を返す。
 * 未知の値・未指定の場合は DEFAULT_LEAGUE にフォールバックする。
 */
function resolveLeagueConfig(league) {
  const key = LEAGUES.indexOf(league) >= 0 ? league : DEFAULT_LEAGUE;
  return { key: key, config: LEAGUE_CONFIG[key] };
}

function doGet() {
  var html = HtmlService.createTemplateFromFile("index").evaluate();
  html.setTitle("J.League xG Dashboard 2026/27");
  html.addMetaTag("viewport", "width=device-width, initial-scale=1");
  return html;
}

/**
 * ダッシュボード表示用データの取得 (league: "j1"|"j2"|"j3")
 */
function getDashboardData(league) {
  const { key, config: CONFIG } = resolveLeagueConfig(league);

  const cache = CacheService.getScriptCache();
  const hourKey = Utilities.formatDate(new Date(), "Asia/Tokyo", "yyyyMMddHH");
  // v10: J1/J2/J3 リーグ切替対応でキャッシュキーにリーグを含めるためバージョンを上げる
  const cacheKey = "dashboard_summary_v10_" + key + "_" + hourKey;
  const cachedData = cache.get(cacheKey);

  if (cachedData) {
    return JSON.parse(cachedData);
  }

  const ss = SpreadsheetApp.getActiveSpreadsheet();

  // 1. ダッシュボードシート取得 (Summary & Last 5)
  // 列構成: Team, Goals, xG, npxG, Goals-xG, GA, xGA, npxGA, GA-xGA, GD, xGD, npxGD, GD-xGD (13列)
  let dashSheet = ss.getSheetByName(CONFIG.DASHBOARD_SHEET);
  let overallData = [];
  let last5Data = [];
  if (dashSheet) {
    overallData = dashSheet.getRange("A4:M24").getValues();
    last5Data = dashSheet.getRange("O4:AA24").getValues();
  }

  // 2. 予測順位シート取得 (Expected Standings & Rank Probs)
  // シーズン開始直後などデータが1件も無い(getLastRow()===0)場合、getRangeの行数指定が
  // 0になり "The number of rows in the range must be at least 1." で例外になるためガードする。
  let expectedData = [];
  let expSheet = ss.getSheetByName(CONFIG.STANDINGS_SHEET);
  if (expSheet && expSheet.getLastRow() > 0) {
    // ヘッダー含め全データを取得 (A1からM21程度を想定)
    expectedData = expSheet.getRange(1, 1, Math.min(expSheet.getLastRow(), 22), 13).getValues();
  }

  // 3. 次節予測取得
  let matchPredData = [];
  const mpSheet = ss.getSheetByName(CONFIG.MATCH_PROB_SHEET);
  if (mpSheet) {
    matchPredData = mpSheet.getRange("B1:I16").getValues();
  }

  const result = {
    league: key,
    leagueLabel: CONFIG.LABEL,
    overall: overallData,
    last5: last5Data,
    expected: expectedData,
    matchPreds: matchPredData
  };

  cache.put(cacheKey, JSON.stringify(result), 3600);
  return result;
}

/**
 * 特定チームの試合結果詳細を取得 (league: "j1"|"j2"|"j3")
 */
function getMatchResultsForTeam(teamName, league) {
  const { key, config: CONFIG } = resolveLeagueConfig(league);

  const cache = CacheService.getScriptCache();
  // v4: J1/J2/J3 リーグ切替対応でキャッシュキーにリーグを含めるためバージョンを上げる
  const cacheKey = "team_matches_v4_" + key + "_" + encodeURIComponent(teamName);
  const cachedData = cache.get(cacheKey);

  if (cachedData) {
    return JSON.parse(cachedData);
  }

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const resultSheet = ss.getSheetByName(CONFIG.RESULT_SHEET);
  if (!resultSheet) return { error: CONFIG.RESULT_SHEET + " シートが見つかりません。" };

  const cleanName = (name) => name.replace(/^\d+_/, "");

  // ヘッダー行のみ(データ0件)の場合、"A2:E1" のような逆転範囲になるためガードする
  if (resultSheet.getLastRow() < 2) {
    return { error: cleanName(teamName) + " の試合データが見つかりません。" };
  }

  const data = resultSheet.getRange("A2:E" + resultSheet.getLastRow()).getValues();

  const teamMatches = [];
  const timeZone = Session.getScriptTimeZone();

  // 1チーム分のレコード数: G, GA, xG, xGA, PK, PKA の6件 (PK/PKA追加により4→6件に変更)
  const RECORDS_PER_TEAM = 6;
  const RECORDS_PER_MATCH = RECORDS_PER_TEAM * 2;

  for (let i = 0; i < data.length; i += RECORDS_PER_MATCH) {
    if (i + RECORDS_PER_MATCH - 1 >= data.length) break;

    const rowTeam1 = data[i];
    const rowTeam2 = data[i + RECORDS_PER_TEAM];

    let mySide = null;
    if (rowTeam1[1] === teamName) {
      mySide = { startIdx: i, oppIdx: i + RECORDS_PER_TEAM };
    } else if (rowTeam2[1] === teamName) {
      mySide = { startIdx: i + RECORDS_PER_TEAM, oppIdx: i };
    }

    if (mySide) {
      const matchDate = data[mySide.startIdx][0];
      const stats = {};
      for (let j = 0; j < RECORDS_PER_TEAM; j++) {
        stats[data[mySide.startIdx + j][3]] = data[mySide.startIdx + j][4];
      }

      teamMatches.push({
        dateObj: new Date(matchDate).getTime(),
        dateStr: Utilities.formatDate(new Date(matchDate), timeZone, "MM/dd"),
        ha: data[mySide.startIdx][2],
        myTeam: cleanName(teamName),
        opponent: cleanName(data[mySide.oppIdx][1]),
        g: stats["G"],
        ga: stats["GA"],
        xg: stats["xG"],
        xga: stats["xGA"]
      });
    }
  }

  if (teamMatches.length === 0) {
    return { error: cleanName(teamName) + " の試合データが見つかりません。" };
  }

  teamMatches.sort((a, b) => b.dateObj - a.dateObj);

  const result = {
    teamName: cleanName(teamName),
    matches: teamMatches
  };

  cache.put(cacheKey, JSON.stringify(result), 1800);
  return result;
}

/**
 * モデル精度サマリーを取得 (直近20試合の平均RPS・累計評価数)
 * Columns: Match Date(A), Home(B), Away(C), H%(D), D%(E), A%(F), Actual(G), RPS(H), Pred Date(I)
 * league: "j1"|"j2"|"j3"
 */
function getModelStats(league) {
  const { key, config: CONFIG } = resolveLeagueConfig(league);

  const cache = CacheService.getScriptCache();
  const hourKey = Utilities.formatDate(new Date(), "Asia/Tokyo", "yyyyMMddHH");
  // v4: J1/J2/J3 リーグ切替対応でキャッシュキーにリーグを含めるためバージョンを上げる
  const statsCacheKey = "model_stats_v4_" + key + "_" + hourKey;
  const cached = cache.get(statsCacheKey);
  if (cached) return JSON.parse(cached);

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = ss.getSheetByName(CONFIG.MODEL_EVAL_SHEET);
  if (!sheet || sheet.getLastRow() < 2) return { totalCount: 0, recentAvgRps: null, lastPredDate: null };

  const lastRow = sheet.getLastRow();
  const data = sheet.getRange(2, 1, lastRow - 1, 9).getValues();

  // RPS列(H=index7)が数値の有効行のみ抽出
  const valid = data.filter(r => r[7] !== "" && !isNaN(parseFloat(r[7])));

  // 直近20試合
  const recent = valid.slice(-20);
  const recentRps = recent.map(r => parseFloat(r[7]));
  const recentAvg = recentRps.length > 0
    ? recentRps.reduce((a, b) => a + b, 0) / recentRps.length
    : null;

  const result = {
    totalCount:    valid.length,
    recentCount:   recent.length,
    recentAvgRps:  recentAvg !== null ? Math.round(recentAvg * 10000) / 10000 : null,
    lastPredDate:  valid.length > 0 ? String(valid[valid.length - 1][8]) : null
  };

  cache.put(statsCacheKey, JSON.stringify(result), 3600);
  return result;
}

