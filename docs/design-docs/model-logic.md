# Model Logic — 数学的・統計的背景

本システムで使用されている予測モデルの詳細。
エージェントは `j_league_lib.py` を変更する前に必ずこのファイルを参照すること。

変更禁止の制約 → [`core-beliefs.md`](core-beliefs.md)

---

## 1. Dixon-Coles モデル

### 背景と問題設定
単純なポアソン分布（独立 2 変数）では、サッカーの低スコア試合（特に 0-0, 1-1）の発生確率を**過小評価**する傾向があります。Dixon & Coles (1997) はこの相関を捉えるための補正パラメータ $\rho$ を提案しました。

### 補正関数 τ（tau）
スコア $(x, y)$ に対して以下の補正係数を元のポアソン確率に乗算します：

$$
\tau(x, y; \lambda, \mu, \rho) =
\begin{cases}
1 - \lambda \mu \rho & (x=0, y=0) \\
1 + \mu \rho         & (x=1, y=0) \\
1 + \lambda \rho     & (x=0, y=1) \\
1 - \rho             & (x=1, y=1) \\
1                    & (\text{otherwise})
\end{cases}
$$

### ρ の符号の重要性

| ρ の値 | τ(0,0) | τ(1,1) | 解釈 |
| :--- | :--- | :--- | :--- |
| ρ < 0（現在: -0.07） | > 1 | > 1 | 0-0, 1-1 が増加 ✅ 実データと整合 |
| ρ > 0 | < 1 | < 1 | 0-0, 1-1 が減少 ❌ 誤り |
| ρ = 0 | 1 | 1 | Dixon-Coles 補正なし（純粋ポアソン） |

**`DIXON_COLES_RHO` は絶対に負の値に保つこと。** → [INV-2](core-beliefs.md)

### 参考文献
- Dixon, M. J., & Coles, S. G. (1997). Modelling Association Football Scores and Inefficiencies in the Football Betting Market. *Journal of the Royal Statistical Society: Series C*, 46(2), 265–280.

---

## 2. 指数的時間減衰（Exponential Time-Decay）

チームの実力は時間とともに変化します。直近の試合ほど高い重みを付与するため、以下の重み $w$ を使用します：

$$w(t) = 2^{-\Delta t / T_{1/2}} = \exp\!\left(-\ln 2 \cdot \frac{\Delta t}{T_{1/2}}\right)$$

| パラメータ | 意味 | 現在値 |
| :--- | :--- | :--- |
| $\Delta t$ | 試合からの経過日数 | (動的) |
| $T_{1/2}$ | 半減期（この日数で重みが 1/2 になる） | `HALF_LIFE_DAYS = 90` |

```
  1.0 ┤●
  0.8 ┤  ╲
  0.6 ┤    ╲
  0.5 ┤      ●  ← 90日後
  0.4 ┤       ╲
  0.2 ┤         ╲
  0.1 ┤           ╲
  0.0 ┤             ●  ← 270日後
       0  90  180  270  (days)
```

旧方式（直近 N 試合 vs 残り全試合の二分法）は廃止。指数減衰は連続的かつスケール不変で理論的に優れています。

---

## 3. ベイズ縮小推定（Bayesian Shrinkage）

シーズン序盤（試合数 $n$ が少ない時期）は、1 試合の結果が attack_rate / defense_rate に過大な影響を与えます。リーグ平均を事前分布として設定し、推定値を引き寄せます：

$$\hat{\mu}_{shrunk} = \frac{n \cdot \hat{\mu}_{observed} + k \cdot \mu_{league}}{n + k}$$

| パラメータ | 意味 | 現在値 |
| :--- | :--- | :--- |
| $n$ | そのチームの試合数 | (動的) |
| $\hat{\mu}_{observed}$ | 観測された加重平均 xG | (動的) |
| $\mu_{league}$ | リーグ全体の平均 xG | (動的) |
| $k$ | 事前分布の強度（= リーグ平均 N 試合相当） | `SHRINKAGE_PRIOR_GAMES = 5` |

$n \gg k$ の場合（シーズン後半）: 観測値がほぼそのまま使われる。
$n \approx k$ の場合（シーズン序盤）: リーグ平均の方向に大きく引き寄せられる。

---

## 4. ホームアドバンテージ（乗算型）

$$\lambda_{home} = r_{atk,H} \times r_{def,A} \times \mu_{league} \times f_{home}$$
$$\lambda_{away} = r_{atk,A} \times r_{def,H} \times \mu_{league}$$

$f_{home}$ は全試合のホーム xG 平均とアウェイ xG 平均の比率：

$$f_{home} = \frac{\overline{xG_{home}}}{\overline{xG_{away}}}$$

乗算型はスケール不変（$λ$ の大小に依存しない）という点で加算型より理論的に優れています。→ [INV-3](core-beliefs.md)

---

## 5. モンテカルロ・シミュレーション

リーグ最終順位を予測するため、残り全試合を $N=10,000$ 回シミュレートします。

```
各試合について:
  [P(home_win), P(draw), P(away_win)] を j_league_lib.predict_match_score() で算出
  ↓
  乱数 ∈ [0, 1) に基づいて結果を分類
  ↓
  勝ち点を加算 → 最終順位を算出

10,000 回繰り返し → 順位の分布から優勝確率・降格確率を計算
```

$N < 10,000$ にすることは禁止。→ [INV-5](core-beliefs.md)

---

## 6. RPS（Ranked Probability Score）

予測精度の定量指標。値が小さいほど良い予測。

$$RPS = \frac{1}{r-1} \sum_{i=1}^{r-1} \left( \sum_{j=1}^{i} p_j - \sum_{j=1}^{i} o_j \right)^2$$

$r=3$ (H/D/A) の場合、$\text{RPS}_{\text{random}} \approx 0.185$。本システムの目標は $0.165$ 以下。

参考: Epstein (1969), Wilks (1990)
