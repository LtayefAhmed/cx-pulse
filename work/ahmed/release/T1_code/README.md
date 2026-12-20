# T1 · Churn in October 2026, team Borntowin

Submitted file: `submissions/t1_clean_v15.csv`, out-of-fold PR-AUC **0.532**, public **0.5663**.

**Data rule.** For test customers this model uses **no information after 30 September 2026**. `t1_4_submit.py` checks it and stops
if any test customer has a BSS month after 202609. No script here opens a SmartCare file.

## Run

```bash
pip install -r requirements.txt
T1_WORK=/path/to/empty/folder ./run_all.sh
```

Needs the hackathon AWS role (S3 read) and a GPU (Tesla T4: about 3 h in total, of which 2 h 20 for the networks).
`SMOKE=1 python t1_3_networks.py` checks the network script in about 5 minutes (one epoch, one seed, separate folder).

| File | Role |
| --- | --- |
| `t1_1_netprep.py` | site x month radio KPIs and incidents |
| `t1_2_stage1.py` | stage 1; writes `store/t1_oct_v5_{val,test}.parquet` |
| `t1_3_networks.py` | three sequence networks; writes `store/t1_{gru,tfm,rel}_{val,test}.parquet` |
| `t1_4_submit.py` | guard on dates, average, calibration; writes `submissions/t1_clean_v15.csv` |

**Reproducibility.** Seeds are fixed, but GPU training and multi-threaded boosting are not bit-for-bit identical, so expect a
very close ranking rather than the same digits. With our stored intermediate scores (kept in the hackathon workspace, not in this repository), `t1_4_submit.py` gives
the submitted file.

## Data read (under `$CXP_S3_ROOT`, the organizers' bucket, for example `s3://<bucket>/Data`)

- `competition/t1_churn/`: `train.csv`, `test.csv`, `bss_history.csv` (test customers stop in September)
- `lot_teams/reclamations/`, `lot_teams/kpi_radio/`, `lot_teams/incidents/`: used "as of" the snapshot month, September at the
  latest for the test customers

## Method

- **Target.** Mobile: active in September (`flag_30` = 1), inactive in October. Maxbox: status `a`, then `s` or `d`.
  Customers who cannot churn get 0 (the others are 66 % of customers and hold 99.9 % of churners).
- **Stage 1.** LightGBM per product on "as of month M" snapshots, with usage, recharges, revenue, contacts, complaints by type,
  trends, rank in the month and home-site network quality; October answers of the training customers enter by customer folds.
- **Networks.** Three sequence models on up to 8 months of BSS, trained on about 780,000 month-to-month transitions plus the
  October answers of the training folds.
- **Final score.** Per product, the plain average of the stage-1 logit and the mean network logit, then Platt calibration to put
  both products on one scale. A fitted second stage was compared and did worse (Mobile 0.685 against 0.690).

| Out-of-fold PR-AUC | Stage 1 alone | Submitted |
| --- | --- | --- |
| Mobile (eligible) | 0.678 | 0.690 |
| Maxbox (eligible) | 0.164 | 0.170 |
| Overall | 0.521 (public 0.5554) | 0.532 (public 0.5663) |

## Withdrawn versions

Versions `stack_v6_full` to `stack_v14` used the SmartCare session files of 22/11 to 10/12 as features. The task text left room
for doubt; the organisers' announcement of 14/12 at 10:01 forbids it. We replaced them with the model above. Their scripts
(`t1_upprep*.py`, `t1_stack_v6.py` to `t1_stack_v14.py`) are not part of this code; they are kept
for transparency in `withdrawn_smartcare/` on `odc-gpu`.
