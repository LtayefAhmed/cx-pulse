# %% s30 — full 5-fold OOF + test for the screen winners (ordinal categories, customer weighting), several seeds
import sys, os, warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, lightgbm as lgb
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__))); from common_t2 import *
NT = int(os.environ.get("NT", 3))
D, meta, classes, trn, tst, y, folds = load(("feats_ahmed_v1", "feats_ahmed_bss", "feats_ahmed_h2", "feats_ahmed_misc", "feats_ahmed_sb"))
f1 = F1W(trn.code.astype(str).values, classes); cnt = trn.groupby("msisdn").msisdn.transform("size").values.astype(float)
for spec in sys.argv[1:]:            # tag:sets:cw:seeds:seed0:extra(k=v;..)
    tag, sets, cw, ns, s0, ex = (spec.split(":") + [""])[:6]; drop = ("sib_",) if tag.startswith("ns_") else (("a_", "h_", "sib_t2", "sib_autre", "sb_oth_t2", "sb_pt_", "sb_same") if tag.startswith("nf_") else None)
    feats = []
    for s in sets.split("+"): feats += meta["feats_v6"] if s == "v6" else [c for c in D.columns if c.startswith(s + "_")]
    feats = [f for f in dict.fromkeys(feats) if not (drop and f.startswith(drop))]; A, T = trn[feats].copy(), tst[feats].copy()
    for c in [c for c in feats if str(A[c].dtype) in ("category", "object")]:
        mp = {k: i for i, k in enumerate(D[c].value_counts().index)}
        for X in (A, T): X[c] = X[c].astype(object).map(mp).astype(float)
    wt = cnt ** -float(cw); oof = np.zeros((len(y), len(classes))); pred = np.zeros((len(tst), len(classes))); ns = int(ns)
    for sd in range(int(s0), int(s0) + ns):
        p = dict(objective="multiclass", num_class=len(classes), learning_rate=0.05, num_leaves=23, min_child_samples=100, feature_fraction=0.4, lambda_l2=5.0,
                 num_threads=NT, verbose=-1, bagging_fraction=0.8, bagging_freq=1, seed=sd)
        p.update({k: float(v) if "." in v else (int(v) if v.isdigit() else v) for k, v in (x.split("=") for x in ex.split(";") if x)})
        if os.environ.get("FULL"):      # refit on every training customer, fixed rounds (median of the folds x 1.12)
            m = lgb.train(p, lgb.Dataset(A, y, weight=wt), int(os.environ["FULL"])); pred += m.predict(T) / (5 * ns); continue
        for a, b in folds:
            m = lgb.train(p, lgb.Dataset(A.iloc[a], y[a], weight=wt[a]), 1500, valid_sets=[lgb.Dataset(A.iloc[b], y[b])], callbacks=[lgb.early_stopping(50, verbose=False)])
            oof[b] += m.predict(A.iloc[b], num_iteration=m.best_iteration) / ns; pred += m.predict(T, num_iteration=m.best_iteration) / (5 * ns)
        log(tag, "seed", sd, "done, last iters", m.best_iteration)
    if os.environ.get("FULL"): np.save(O + f"oof/{tag}_full.npy", pred * 5); log("FULL refit saved", tag); continue
    np.save(O + f"oof/{tag}_oof.npy", oof); np.save(O + f"oof/{tag}_pred.npy", pred)
    log(f"FULL {tag} nf={len(feats)} | logloss {-np.log(oof[np.arange(len(y)), y] + 1e-12).mean():.4f} | raw {f1(oof.argmax(1)):.4f}")
