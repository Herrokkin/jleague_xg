# FRONTEND.md

GAS（Google Apps Script）ダッシュボード (`gas/index.html`) の設計・実装指針。

---

## 🖥️ 概要

本システムのフロントエンドは **Google Apps Script (GAS)** でホストされる単一 HTML ファイルです。
データは Google Spreadsheet から直接取得し、クライアントサイド JavaScript で描画します。

ファイルパス: `gas/index.html`

---

## 🏗️ アーキテクチャ

```
[User Browser]
     │
     ▼
[GAS Web App (gas/index.html)]
     │  google.script.run / SpreadsheetApp
     ▼
[Google Spreadsheet]
  ├── 2026_ExpectedStandings  ← 順位予測
  ├── 2026_MatchProbs         ← 次節確率
  └── 2026_Result             ← 試合結果 (参照)
```

---

## 📐 UIコンポーネント構成

| コンポーネント        | セクション ID  | データソース                 | 説明                       |
| :-------------------- | :------------- | :--------------------------- | :------------------------- |
| **Standings Table**   | `#standings`   | `ExpectedStandings` シート   | 期待順位・勝ち点・各種確率 |
| **Match Probs Table** | `#match-probs` | `MatchProbs` シート          | 次節H/D/A確率・最頻スコア  |
| **Form (Last 5)**     | `#form`        | `Result` シート（直近5試合） | チームの直近フォーム       |
| **RPS Badge**         | `#rps-badge`   | `ModelEvaluation` シート     | 最新の RPS 値              |

---

## 🎨 デザイン方針

- **フレームワーク不使用:** 依存関係を最小化するため Vanilla HTML/CSS/JS で実装する。
- **モバイル対応:** SP サイズ（375px〜）でも主要テーブルが横スクロールなしで閲覧できること。
- **ダークモード非対応:** 現状は Light mode のみ（ユーザー要望があれば追加検討）。
- **J.League カラーパレット:**
  ```css
  --color-primary: #003087; /* Jリーグ ブルー */
  --color-accent: #e8003d; /* アクセント レッド */
  --color-bg: #f5f7fa;
  --color-surface: #ffffff;
  --color-text: #1a1a2e;
  --color-text-muted: #6b7280;
  ```

---

## 🔧 実装上の注意事項

---

## 🎨 デザイン指針 (Dashboard UI Guidelines)

| 項目 | 原則 |
| :--- | :--- |
| **ミニマリズム** | 不要な装飾を排し、データ密度と読み取りやすさを優先する |
| **Emoji 禁止** | インターフェース、見出し、説明文に絵文字を使用しない |
| **色の最小化** | 意味のある強調（Top3/Bottom3, 精度警告等）を除き、配色はニュートラルに保つ |
| **日英併記** | 各種説明・見出しは英語を主、日本語を従として併記する |
| **ソート精度** | パーセンテージや数値文字列は常に数値として正しくソートされること |

---

## 🔧 実装上の注意事項

### GAS 固有の制約
- `google.script.run` は非同期（Promise ではなく コールバック）パターンを使用する。
- GAS のキャッシュ (`CacheService`) を活用し、Spreadsheet への API 呼び出しを最小化する。
- HTML ファイルは GAS エディタから `doGet()` で配信する。ローカルプレビューは開発用 HTTP サーバーを使う。

### データ取得パターン
```javascript
// ✅ 推奨: コールバックパターン
google.script.run
  .withSuccessHandler(onDataLoaded)
  .withFailureHandler(onError)
  .getStandingsData();

// 🚫 禁止: fetch() で Spreadsheet を直接叩かない（CORS エラー）
```

### テーブルレンダリング
- 確率値は `(value * 100).toFixed(1) + '%'` の形式で表示する。
- 降格圏（下位 3 チーム）は行に `class="relegation-zone"` を付与し、赤系で強調する。
- ACL 圏（上位 3 チーム）は行に `class="acl-zone"` を付与し、青系で強調する。

---

## 🧪 ローカル開発・テスト

### 1. ローカルプレビュー
`gas/dev_test.html` を使用することで、GAS 環境なしで動作確認が可能です。

```bash
cd gas/
sudo python3 -m http.server 80
# → http://localhost/dev_test.html でプレビュー
```
※ `dev_test.html` は `mock_backend.js` と `index.html` を結合したデバッグ用ファイルです。
※ ポート 80 の使用には `sudo` が必要な場合があります。

### 2. 自動テスト (E2E)
Playwright を使用した自動テストが `tests/test_dashboard.py` に用意されています。

```bash
# テスト実行 (プロジェクトルート)
PLAYWRIGHT_BROWSERS_PATH=./.playwright-browsers ./venv/bin/python -m pytest tests/test_dashboard.py
```
テスト項目:
- 数値ソートの正確性 (100% vs 9% 等)
- 日英併記の網羅性
- Emoji の完全削除確認
- データの正常ロード

---

## 🔗 関連ドキュメント


---

## 🔗 関連ドキュメント

- ダッシュボードが参照する Spreadsheet のスキーマ → `docs/generated/db-schema.md`
- フロントエンドの品質基準 → `QUALITY_SCORE.md`
