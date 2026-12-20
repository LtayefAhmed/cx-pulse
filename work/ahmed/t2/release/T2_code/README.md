# T2 · Contact typology: code of the final submission

Team Borntowin. Rebuilds `t2_v8_more_seeds.csv` (11,908 test contacts, columns `contact_id,typologie`) from the files on S3.
Code only: no data, no trained model, no credentials.

## Run

```bash
python3.12 -m venv venv && . venv/bin/activate && pip install -r requirements.txt
bash run_all.sh            # everything; use "bash run_all.sh features" to stop after the features
```

Settings are at the top of `run_all.sh` and can be given as environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `T2_WORK` | `$HOME/t2_work` | features, probabilities, logs, submission |
| `T2_STORE` | `$T2_WORK/store` | tables built from S3 |
| `CXP_S3_ROOT` | none | the organizers' bucket, for example `s3://<bucket>/Data` |
| `T2_BUCKET`, `T2_PREFIX` | taken from `CXP_S3_ROOT` | override the bucket and the prefix separately |
| `NT` | 7 | threads |
| `PY` | `python` | interpreter |

A finished step leaves a marker in `$T2_WORK/done`, so a stopped run resumes where it was. Logs are in `$T2_WORK/logs`.
The scripts print counts, feature names and scores only, never data rows.

**Machine used:** EC2 r6i.2xlarge (8 vCPU, 64 GB, no GPU), Amazon Linux, Python 3.12.16, read access to the bucket.

## S3 files read (under `Data/`)

- `competition/t2_typology/`: `train.csv`, `test.csv`, `sample_submission.csv`, `typologies.csv`
- `lot_teams/reclamations/`: mobile and Maxbox contact logs
- `lot_teams/bss/`: mobile and Maxbox
- `lot_teams/incidents/`: `incidents_2026.csv`, `incidents_sites_2026.csv`
- `lot_teams/kpi_radio/`: 4G and 5G daily files

## What information is used

- Nothing dated after the contact is used as an input. BSS stops at the month before the contact, site KPIs at the day before.
- **Contacts with the same customer and the same timestamp as the contact are used** (`sib_*`, `sb_*`: size of the group, order of the
  ids, site, lines, CRM month). They are not strictly earlier than the contact; we state it openly because it matters: without
  `sib_*` the same model loses about 0.02 weighted F1.
- For earlier contacts we use whether they are in the T2 files (train or test). It is derived the same way for all customers.
- `mois_crm` is used as given in the test file; for about 2 % of contacts it is later than the contact's month.
- The typologies filled in the contact log are never read by a feature. Training labels come from `train.csv` only, and neighbour
  features use labels of other training customers' earlier contacts.

## Steps

| Step | Script | Approx. time |
|---|---|---|
| Tables and base features | `s00_store.py` | 1 min |
| Feature blocks | `s01*.py` (`s01e_te.py` is only read by `s01f_misc.py`) | under 1 min |
| 7 LightGBM models, 5 folds | `s02_train.py`, `s30_full.py`, blended by `s40_blend_lgb.py` | 25 to 35 min |
| GRU, GRU + site KPIs, transformer, 5 folds | `s60_gru.py` | 8 + 12 + 45 min |
| CatBoost on 12 code groups, 5 folds | `s62_cbg.py` | 10 to 20 min |
| Specialists for RET632/634/633/RES761, 5 folds | `s49_spec.py`, `s48b_addspec.py` | 5 to 10 min |
| Refits on all training customers | same scripts with `FULL=` or `--full 1` | 50 to 60 min |
| Blend, chain filter, neighbour stage, decoding, checks | `s42`, `s74`, `s75`, `s41`, `s45`, `s32` | 3 min |

About 3 hours in total with 7 threads. The times come from our own runs, some of which used 3 to 6 threads.

The test predictions come from the full refits. The five-fold versions are needed too: they set the chain strength, the neighbour
coefficients and the decoding constants, and they give the local score (weighted F1 0.4038, logloss 1.7986; folds grouped by customer).

## Seeds and reproducibility

All seeds are fixed in `run_all.sh` and in the scripts (folds: `StratifiedGroupKFold`, `random_state=0`). Results are still not bit-identical:
LightGBM, CatBoost and PyTorch sum in a different order when the number of threads changes, and our original runs used 3 to 7 threads.
For scale: adding 13 network seeds and 3 LightGBM seeds changed 0.9 % of the predicted codes.

Compare a rebuilt file with the submitted one:

```bash
python s90_check.py $T2_WORK/submissions/t2_v8_more_seeds.csv submitted.csv
```

## Verification of this package

Done on 14/12 in an empty directory, with the source files read again from S3:

- **Tables and features (part 1 of `run_all.sh`) were re-run in full.** All compared tables, the base feature table and the seven
  feature files have the same row counts and equal values in every compared column as the ones used for the submission.
  (The original base table had 9 more columns that no submitted model uses; they are not rebuilt.)
- **The final stages (blend, chain filter, neighbour stage, decoding) were re-run** on the saved probabilities of our original models:
  100.00 % of the codes equal the submitted file.
- **Training scripts:** the network, CatBoost and LightGBM refit scripts were started from this package in shortened form and wrote
  their outputs. The specialist script was started only; it ran without error until we stopped it.
- **Not done when this package was made:** the complete training (parts 2 and 3) from start to end. So we have not yet measured how many
  codes of a full rebuild equal the submitted file; expect close to, but not exactly, 100 %.

## Team

Built in 22 hours at the Orange AI Hackathon, TSYP 2026 (team Borntowin). Not affiliated with or endorsed by Orange.
