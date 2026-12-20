# T3 · QoE score, team Borntowin

Produces the submitted file `t3_v22_1_maxbox_refit.csv` (public Pearson 0.6818, Spearman 0.6778).
**A fixed formula, no machine-learning model.** Parameters, weights, reasons and limits: `T3_FORMULA.md`.

```bash
pip install -r requirements.txt              # Python 3.12
T3_WORK=/path/to/empty/folder ./run_all.sh   # about 25 min, hackathon AWS role needed (S3 read)
```

`T3_REFERENCE=/path/to/submitted.csv python3.12 t3_2_score.py` also prints the largest difference with a submitted file.
The calculation is deterministic.

Data read under `$CXP_S3_ROOT` (the organizers' bucket, for example `s3://<bucket>/Data`): `competition/t3_segmentation/customers.csv`, `lot_teams/bss/` (October
status), `lot_teams/reclamations/` (October and November contacts), `lot_teams/smartcare/` and `lot_teams/smartcare_userplane/`.
