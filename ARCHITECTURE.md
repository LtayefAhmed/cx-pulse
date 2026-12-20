# CX PULSE — Project architecture and model choices

> Team reference. Read with `tasks (1).md`, `task-*.md`, `data.md`, `dictionnaire.md`, `rules.md`, `web-app.md`.

## 0. What we are scored on

| Deliverable | How it is judged | Weight in our planning |
| --- | --- | --- |
| **T1 · Churn** (October) | PR-AUC, leaderboard → **overall ranking** | High |
| **T2 · Typology** of a contact | Weighted F1, leaderboard → **overall ranking** | High |
| **T3 · QoE score** 0–100, explainable formula, **no ML** | Pearson + Spearman vs November churn, plus jury | Medium (jury + feeds the app) |
| **T4 · Web app** (map + customer view + actions + agent) | Jury, live demo, code read | High (it's the "product") |
| Pitch | 5 slides / 5 min / one decision | Last 2 h |

The overall ranking is the **mean of T1 and T2**, so those two get the modelling effort. T3 and T4 win the jury.
**5 submissions per task per day**: every submission must first beat our own local validation.

---

## 1. Hard constraints that shape the design

1. **Data never leaves the AWS workspace.** No laptop copy, no git, no public AI service. Derived files (Parquet, models,
   submissions) live only on EC2 and are deleted at the end of the event. Code goes to git; data never does (`.gitignore`).
2. **The only LLMs are Bedrock models in `eu-north-1`** (Nova Lite for text, Titan Embeddings V2 for vectors). The agent
   therefore runs on Bedrock, which keeps the data inside AWS and the rules satisfied.
3. **No leakage in time.** T1: test customers stop at 30 September, so features use ≤ September only. T2: only information
   dated **before** `creation_date`. T3: no model, a formula.
4. **Amounts are masked** (secret multiplier): use ranks, ratios and trends, never absolute amounts.
5. **The workspace is private** (no public IP): the app is demoed through an SSH tunnel (`ssh -L 8000:localhost:8000 <your-instance>`).

---

## 2. System overview

```
             S3  Data/lot_teams/  +  Data/competition/          (read-only, ~30 GB, never copied off AWS)
                              │
                              ▼   DuckDB (httpfs, reads CSV / CSV.GZ in place, multi-threaded, out-of-core)
   ┌──────────────────────────────────────────────────────────────────────────────┐
   │ 1. INGEST  →  ~/cx-pulse/store/*.parquet   (aggregated, typed, joined keys)   │
   │    customers_month · contacts · site_day_qos · site_hour_degr · incidents_site │
   │    cust_voice_qoe · cust_data_qoe · sites_geo · cells                         │
   └──────────────────────────────────────────────────────────────────────────────┘
                              │
          ┌───────────────────┼────────────────────┬────────────────────┐
          ▼                   ▼                    ▼                    ▼
   2a. T1 churn model   2b. T2 typology model  2c. T3 QoE formula   2d. Site QoS score (M2)
   LightGBM + CatBoost  LightGBM multiclass    weighted notes /100  KPI thresholds → /100
   + SHAP reasons       + per-class tuning     + per-param breakdown + probable cause
          │                   │                    │                    │
          └───────────────────┴─────────┬──────────┴────────────────────┘
                                        ▼
                     3. SERVING TABLES  (~/cx-pulse/store/serve/*.parquet)
            customer_360 · site_360 · gouvernorat_360 · actions · model_cards
                                        │
                  ┌─────────────────────┴──────────────────────┐
                  ▼                                            ▼
     4a. FastAPI backend (DuckDB, read-only)        4b. AI agent (Bedrock Nova Lite,
         /map /site /customer /actions /export          tool use over the same API,
                  │                                      every number cites its table)
                  ▼
     4c. Web front-end (React + Vite + MapLibre GL): map drill-down, customer view, actions, chat
```

### Why DuckDB for the data layer (vs alternatives)

| Option | Verdict | Why |
| --- | --- | --- |
| **DuckDB** ✅ | Chosen | Reads CSV/GZ straight from S3, columnar and multi-threaded, spills to disk when larger than RAM. One SQL `GROUP BY` over the 177 M Maxbox sessions runs in minutes on 4 vCPU / 32 GB. The same engine serves the app. |
| pandas `chunksize` | For small files only | Works, but every aggregation becomes a hand-written chunk loop, it's single-threaded, and an easy mistake brings back the out-of-memory freeze we had on the t3.medium. |
| Spark / Glue / Athena | Rejected | Setup cost and IAM permissions we may not have; overkill for 30 GB in 24 h. |

The **Parquet store** is the contract between steps: each step reads Parquet and writes Parquet, so teammates can work in
parallel and nobody re-reads 30 GB of CSV.

---

## 3. Ingest layer (M1) — what we build once

| Table | Source | Grain | Key content |
| --- | --- | --- | --- |
| `customers_month` | `bss/*` + `t1_churn/bss_history` | msisdn × month | status, churn flags, usage, recharges, SOS, offer, home `site`, `localisation` |
| `contacts` | `reclamations/*` | contact | date, `mois_crm`, family, typology (where known), `site_mentionne` |
| `site_day_qos` | `kpi_radio/*_daily` | site × day × techno | KPI values + **bon / dégradé / mauvais** class from the dictionary thresholds |
| `site_hour_degr` | `kpi_radio_hourly/*` | site × day | share of busy hours with `degradation_flag`, `site_down_flag`, top `rca_id` |
| `incidents_site` | `incidents/*` | site × incident | start, duration, criticité, famille |
| `cust_voice_qoe` | `smartcare/smartcare_voix_cdr` | msisdn | calls, setup success %, drop %, setup delay, abnormal release % |
| `cust_data_qoe` | `smartcare_userplane/*` | msisdn × service | throughput (vs technology median), RTT (`dl_rtt_us`/1000), TCP retrans, page success/delay, video stalls/initial buffer, VoIP quality |
| `sites_geo` | `inventaire/*` | site | lat/lon, gouvernorat, ville, technologies |

Join keys (from `data.md`): **msisdn** links customers; **`site_code` = first 8 characters** of a cell or node name links
KPIs ↔ inventory ↔ incidents ↔ BSS home site. A **quality report** (volumes, missing values, duplicates, join rate) is
written alongside, as required by M1.

---

## 4. Model choices, task by task

### T1 · Churn in October → **LightGBM (main) + CatBoost (blend), temporal validation, SHAP**

**Data shape:** 111 k train customers, 2.6 % positives, monthly panel Jan→Sep (+Oct for train). Pure tabular time series.

**Approach**
1. **Rolling monthly snapshots** to multiply training data. For each target month *m* in Jun→Oct, build features from
   months ≤ *m*−1 and use the label at *m*. Test customers' own past months are valid training rows too (only their October is hidden).
   That's ~5× more positives than the October rows alone.
2. **Validation = predict September from ≤ August** (same temporal setup as the real task). Report PR-AUC there; this is
   the "performance on a test period" the rules require.
3. **Features** (all ≤ September):
   - churn history: last month's flag, count of churn months, months since last churn, last `contract_status` and its transitions a→s→a
   - activity: `flag_30`, zero-usage months, trends (last month / mean of the 3 before), slopes on data, voice, recharge
   - value and credit: recharge rank, SOS dependency (SOS purchases / recharge), option usage
   - profile: `life_time`, offer, `type_offre`, `prgname`, sales channel type, `ligne_pdt`
   - experience: home-site QoS score and incidents in Aug/Sep; complaints by family in the last 1 and 3 months
4. **Final model:** LightGBM, refit on all labelled snapshots including October. Blend with CatBoost by rank average if
   validation improves.

**Why this model**

| Candidate | Verdict | Reason |
| --- | --- | --- |
| **LightGBM** ✅ | Main | State of the art on tabular data, fast on 500 k+ rows, handles missing values and non-linear trends, native categoricals. Works well with SHAP. |
| **CatBoost** ✅ | Blend | Strong on high-cardinality categoricals (offer, sales channel). Errors differ from LightGBM's, so a rank average usually adds a little PR-AUC. |
| Logistic regression | Baseline only | Gives an interpretable floor and a sanity check, but misses interactions (e.g. low recharge *and* past churn). |
| Random forest | Rejected | Ranks the rare class worse than boosting; slower; no advantage here. |
| LSTM / Transformers / TabNet | Rejected | 9 monthly steps per customer is too short for sequence models to beat engineered lags. Costly to tune in 24 h, and hard to explain. |
| SMOTE / oversampling | Rejected | PR-AUC depends only on ordering; resampling adds noise. We use class weights or nothing. |

**ODC impact:** each customer gets a ranked churn probability plus its **top 3 SHAP reasons** ("2 churn months in the last
4", "recharge −60 %", "home site degraded 40 % of busy hours"). Customer care calls the right people with the right script,
and network investment can be tied to churn at risk.

---

### T2 · Typology of a contact → **LightGBM multiclass + rare-code grouping + per-class threshold tuning**

**Data shape:** 43.9 k train contacts, 112+ codes, very imbalanced; customers are **disjoint** between train and test;
**no text**; T2 test customers have **no typology history** (blanked).

**Approach**
1. **Context features at the contact date** (strictly before `creation_date`):
   - contact itself: product, `plusieurs_lignes`, `site_mentionne` filled or not, hour/weekday, `mois_crm` − creation month
   - **contact behaviour**: number of contacts in the previous 1/7/30 days, rank of this contact for the customer, gap since
     the previous one (repeat callers are mostly technical)
   - BSS at the previous month: status (a/s/d → resiliation/commercial), churn flag, recharge trend, SOS (→ `REC541 Perte de solde`)
   - network: home-site and mentioned-site degradation and incidents in the 1/3/7 days before (→ `RET632/RET634`)
   - SmartCare (only for contacts after 12/11 or 22/11): the customer's recent failure rates
2. **Model:** LightGBM multiclass. Codes with < ~30 examples are grouped into their family's most frequent code. Weighted
   F1 is dominated by frequent codes, so a rare code guessed wrong costs almost nothing.
3. **Decision tuning:** multiply each class probability by a factor learned on out-of-fold predictions to maximize
   **weighted F1**. Cheap, and often +2–5 points.
4. **Validation:** `GroupKFold` by msisdn, the same split logic as the real train/test.
5. Optional, if it helps on validation: a **two-stage** model (family first: technique/commerciale/résiliation, then code within the family).

**Why this model**

| Candidate | Verdict | Reason |
| --- | --- | --- |
| **LightGBM multiclass** ✅ | Main | Handles 100+ classes and mixed features well, trains in seconds, and is a "small model" as the rules require. |
| Hierarchical (family → code) | Try | Uses the code structure (RET/REC/RES); helps when families separate well. |
| Logistic regression / kNN | Baseline | Quick floor; we must beat the 0.1216 majority baseline by a wide margin. |
| LLM (Nova Lite) / text models | Rejected | **There is no text**, so a language model has nothing to read. It would add latency and hallucination risk for no gain. |
| Deep MLP | Rejected | 44 k rows of tabular data: boosting wins and is easier to explain. |

**ODC impact:** predicting **why a customer will call before they call** means routing to the right skill (technical vs
commercial), pre-filling the CRM, and fixing the known cause (site incident, failed recharge) proactively, which cuts
repeat contacts.

---

### T3 · QoE score 0–100 → **transparent weighted formula (no ML), weights justified by data**

**What is measured:** Pearson and Spearman between our score and **November churn**, on pairs **matched on product, offer,
tenure and traffic**. Volume of usage does not help; **quality** must separate churners from non-churners.

**Formula structure** (follows the Cahier des charges grid, which we justify and adapt):

```
note(indicator) = 100 × (good + 0.5 × degraded) / eligible events     # thresholds from the dictionary
score(usage)    = Σ note × weight      (weights sum to 100 % within the usage)
QoE(customer)   = Σ score(usage) × usage share      (only usages the customer actually has)
```

| Usage | Parameters (example weights, to be tuned) | Source |
| --- | --- | --- |
| Voice (mobile) | setup success 30 % · setup delay 15 % (≤3 s / 3–6 s / >6 s) · no drop 25 % · abnormal release / quality 30 % | SmartCare voix |
| Data / browsing | session or page success 25 % · RTT 25 % (≤50 / 50–100 / >100 ms) · throughput vs technology median 35 % · TCP retrans / no cut 15 % | user plane WEB |
| Video streaming | start success 20 % · initial buffer 20 % (≤2 / 2–5 / >5 s) · stall time 40 % · low-definition time 20 % | user plane Streaming |
| Maxbox access | availability / failure 40 % · stability (cuts per day) 30 % · throughput vs median of the offer 30 % | user plane Maxbox |
| Network (all) | home-site QoS score (daily KPIs classed by threshold) · share of degraded busy hours · incidents in November | KPI radio, hourly, incidents |

**How we choose the weights (no ML, but evidence-based):** for each parameter we measure its **univariate association**
with proxies we can observe: technical complaints in November and October churn vs site quality. We keep the
parameters that separate, then set weights proportional to that separation, rounded and documented. Every weight goes in a
table with its reason, which is exactly what the jury reads.

**Distribution matters for Pearson:** a final **monotone, explainable mapping** onto the 0–100 grid (≥ 90 very good …
< 50 critical) spreads bad experiences towards 0. That improves the linear measure without changing the ranking (Spearman).

**Customers without QoE data:** flagged "not evaluated" in the app. For the submission they get their **home-site network
score** (a documented fallback), never a constant.

**Why not ML here:** the task forbids it. A formula also makes the app explainable: every score breaks down into its parameters.

---

### Site QoS score and degraded zones (M2, M3, M9) → **rules from the dictionary thresholds**

Each daily KPI is classed good/degraded/bad with the dictionary thresholds; the site score /100 uses the same note formula.
The **probable cause** comes from which family fails: load/PRB/congestion → *saturation*; availability/site down/incidents →
*availability*; CQI/interference/RTWP → *coverage/radio*. The hourly `rca_id` is used when present.
**Curative action plan:** sites ranked by `customers impacted × recurrence (weeks degraded) × churn risk at stake`.

### M7 · Degradation forecast (stretch goal) → **LightGBM on site × day**, with calendar features (weekday, Ramadan, events), lags of load and degradation. Validated on the last month. Do this only after T1–T4 are solid.

---

## 5. Web app (T4) and AI agent

| Layer | Choice | Why (vs alternatives) |
| --- | --- | --- |
| API | **FastAPI** + DuckDB over Parquet | Async, auto-documented (`/docs`), Python like the models; DuckDB answers map aggregations in ms. Flask is slower to write; Django is overkill. |
| Front-end | **React + Vite + MapLibre GL** | Real drill-down (gouvernorat → délégation → site → customers), click-to-open side panel, layer toggles, as the Cahier asks. **Streamlit** is faster to start but can't do click-on-map drill-down and side panels well; it's the fallback if we're short on time. |
| Map base | Tunisia ADM1/ADM2 boundaries (geoBoundaries gbOpen, the source the Cahier mock-ups use) + site points from `sites_geo` | Public open data, downloaded *into* AWS (no data goes out). |
| Agent | **Bedrock Nova Lite, Converse API with tool use** | The only allowed LLM, and it runs in-region. **Tool use** means the model never invents a number: it calls our API (`get_customer`, `explain_score`, `top_sites`, `compare_zones`, `export_population`) and answers with the returned values plus their source table and period. |
| Agent knowledge | Titan Embeddings V2 over `dictionnaire.md` + our method notes | Answers "what does CQI mean / why this threshold" from documents, with citations. |
| Actions | Export CSV / create action / filter map | **Always confirmed by the user** before execution (Cahier requirement). |

Screens: **Executive view** (scores per usage, trend, prioritized action plan) · **Map** (layers: QoE, site QoS, churn
risk, complaints, technologies; filters: period, product line, offer, segment, usage, gouvernorat) · **Customer 360**
(churn risk + SHAP reasons, predicted next contact reason, QoE + parameter breakdown) · **Chat**.

---

## 6. Repository layout

```
odc2/ (this folder = git repo, code only, NO data)       EC2: ~/cx-pulse/ (same code, synced) + store/ (data, never in git)
├── ARCHITECTURE.md        this file
├── README.md              how to reproduce every submission (required deliverable)
├── *.md                   organisers' docs (tasks, data, dictionary, rules, web app)
├── reference/             Cahier des charges, AWS setup guide, kickoff slides
├── notebooks/             01_explore_data.ipynb … (exploration, run on EC2)
├── src/cxpulse/
│   ├── config.py          S3 paths, store paths, constants
│   ├── ingest/            M1: DuckDB SQL → store/*.parquet + quality report
│   ├── features/          feature builders per task
│   ├── models/            t1_churn.py · t2_typology.py · t3_qoe.py · site_qos.py
│   └── serve/             builds customer_360 / site_360 / actions tables
├── app/
│   ├── api/               FastAPI + agent (Bedrock tools)
│   └── web/               React + Vite + MapLibre
├── scripts/               sync_to_ec2.sh, run_all.sh
└── submissions/           (on EC2 only, git-ignored)
```

**Workflow:** edit code here → `scripts/sync_to_ec2.sh` pushes **code only** to `~/cx-pulse` → run on EC2 → results stay
on EC2. Teammates in the VS Code remote window work in `~/cx-pulse` directly and commit from there.

---

## 7. Plan (remaining time)

| # | Block | Output | Owner |
| --- | --- | --- | --- |
| 1 | Ingest M1 + quality report | `store/*.parquet` | |
| 2 | T1 features + LightGBM + temporal validation → **first submission** | `submissions/t1_*.csv` | |
| 3 | T2 features + LightGBM + F1 tuning → **first submission** | `submissions/t2_*.csv` | |
| 4 | Site QoS score + T3 formula v1 → **submission**, then weight iterations | `submissions/t3_*.csv` | |
| 5 | Serving tables + FastAPI | `serve/*.parquet`, API up | |
| 6 | Front-end map + customer view + actions | demo-able app | |
| 7 | Agent (Nova Lite tool use) | chat in app | |
| 8 | README, demo video, Drive link, EC2 instance list, pitch | deliverables | |

Rule of thumb: a **first valid submission for T1 and T2 early** (simple model), then improve. Never spend the last
submissions of the day without a local validation gain.
