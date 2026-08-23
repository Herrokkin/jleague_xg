/**
 * J1 xG Dashboard 2026/27 - GAS Backend
 */

const CONFIG = {
  DASHBOARD_SHEET: "2026-27_Dashboard",
  RESULT_SHEET: "2026-27_Result",
  STANDINGS_SHEET: "2026-27_ExpectedStandings",
  MATCH_PROB_SHEET: "2026-27_MatchProbs",
  MODEL_EVAL_SHEET: "2026-27_ModelEvaluation"
};

function doGet() {
  var html = HtmlService.createTemplateFromFile("index").evaluate();
  html.setTitle("J1 xG Dashboard 2026/27");
  html.addMetaTag("viewport", "width=device-width, initial-scale=1");
  return html;
}

/**
 * ダッシュボード表示用データの取得
 */
function getDashboardData() {
  const cache = CacheService.getScriptCache();
  const hourKey = Utilities.formatDate(new Date(), "Asia/Tokyo", "yyyyMMddHH");
  // v9: npxGD列追加に伴うDashboardシートの列拡張(A:L→A:M, N:Y→O:Z)でキャッシュ内容が変わるためバージョンを上げる
  const cacheKey = "dashboard_summary_v9_" + hourKey;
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
  let expectedData = [];
  let expSheet = ss.getSheetByName(CONFIG.STANDINGS_SHEET);
  if (expSheet) {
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
    overall: overallData,
    last5: last5Data,
    expected: expectedData,
    matchPreds: matchPredData
  };

  cache.put(cacheKey, JSON.stringify(result), 3600);
  return result;
}

/**
 * 特定チームの試合結果詳細を取得
 */
function getMatchResultsForTeam(teamName) {
  const cache = CacheService.getScriptCache();
  // v3: PK/PKA追加で1試合あたりのレコード数が8→12件に変わったためバージョンを上げる
  const cacheKey = "team_matches_v3_" + encodeURIComponent(teamName);
  const cachedData = cache.get(cacheKey);

  if (cachedData) {
    return JSON.parse(cachedData);
  }

  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const resultSheet = ss.getSheetByName(CONFIG.RESULT_SHEET);
  if (!resultSheet) return { error: CONFIG.RESULT_SHEET + " シートが見つかりません。" };

  const data = resultSheet.getRange("A2:E" + resultSheet.getLastRow()).getValues();
  const cleanName = (name) => name.replace(/^\d+_/, "");
  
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
 */
function getModelStats() {
  const cache = CacheService.getScriptCache();
  const hourKey = Utilities.formatDate(new Date(), "Asia/Tokyo", "yyyyMMddHH");
  // v3: 2026/27シーズン移行に伴うシート切替でキャッシュ内容が変わるためバージョンを上げる
  const statsCacheKey = "model_stats_v3_" + hourKey;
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

