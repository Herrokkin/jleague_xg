/**
 * Mock data for local development of J1 xG Dashboard
 */
const MOCK_DATA = {
  getDashboardData: {
    overall: [
      ["Team", "G", "xG", "npxG", "G-xG", "GA", "xGA", "npxGA", "GA-xGA", "GD", "xGD", "npxGD", "GD-xGD"],
      ["1_Kashima Antlers", 10, 8.5, 7.7, 1.5, 5, 6.2, 6.2, -1.2, 5, 2.3, 1.5, 2.7],
      ["2_Machida Zelvia", 9, 9.2, 9.2, -0.2, 6, 5.8, 5.0, 0.2, 3, 3.4, 4.2, -0.4],
      ["3_Sanfrecce Hiroshima", 8, 10.1, 10.1, -2.1, 4, 4.5, 4.5, -0.5, 4, 5.6, 5.6, -1.6]
    ],
    last5: [
      ["Team", "G", "xG", "npxG", "G-xG", "GA", "xGA", "npxGA", "GA-xGA", "GD", "xGD", "npxGD", "GD-xGD"],
      ["1_Kashima Antlers", 3, 2.1, 1.3, 0.9, 1, 1.5, 1.5, -0.5, 2, 0.6, -0.2, 1.4],
      ["2_Machida Zelvia", 2, 2.5, 2.5, -0.5, 2, 1.8, 1.0, 0.2, 0, 0.7, 1.5, -0.7]
    ],
    expected: [
      ["Team", "xPoints", "Points", "Played", "Goals", "xG/G", "GA", "xGA/G", "Champion", "ACL Top3", "Relegation"],
      ["1_Kashima Antlers", 75.2, 72, 34, 1.8, 1.6, 1.0, 1.1, 100.0, 100.0, 0.0],
      ["2_Cerezo Osaka", 45.1, 42, 34, 1.2, 1.1, 1.3, 1.4, 9.0, 15.5, 2.1],
      ["3_Consadole Sapporo", 30.5, 28, 34, 0.9, 1.0, 1.8, 1.7, 0.1, 0.5, 85.4]
    ],
    matchPreds: [
      ["Home", "Away", "H%", "D%", "A%", "xG_H", "xG_A", "Scores"],
      ["1_Kashima Antlers", "2_Cerezo Osaka", 0.65, 0.20, 0.15, 2.1, 1.1, "2-1 (12%), 1-0 (10%), 2-0 (9%)"]
    ]
  },
  getModelStats: {
    totalCount: 150,
    recentCount: 20,
    recentAvgRps: 0.1852,
    lastPredDate: "2026-05-10"
  },
  getMatchResultsForTeam: {
    teamName: "Kashima Antlers",
    matches: [
      {
        dateStr: "05/03",
        ha: "H",
        myTeam: "1_Kashima Antlers",
        opponent: "2_Cerezo Osaka",
        g: 2,
        ga: 1,
        xg: 1.8,
        xga: 1.2
      }
    ]
  }
};

/**
 * Mock google.script.run for local testing
 */
window.google = {
  script: {
    run: {
      _nextHandler: null,
      _nextFailHandler: null,
      withSuccessHandler: function(handler) {
        const runner = Object.create(this);
        runner._handler = handler;
        return runner;
      },
      withFailureHandler: function(failHandler) {
        this._failHandler = failHandler;
        return this;
      },
      getDashboardData: function() {
        const h = this._handler;
        setTimeout(() => h(MOCK_DATA.getDashboardData), 100);
      },
      getModelStats: function() {
        const h = this._handler;
        setTimeout(() => h(MOCK_DATA.getModelStats), 150);
      },
      getMatchResultsForTeam: function(teamName) {
        const h = this._handler;
        setTimeout(() => h(MOCK_DATA.getMatchResultsForTeam), 200);
      }
    }
  }
};
