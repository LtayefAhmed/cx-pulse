# %% s62 — CatBoost on 12 code groups (9 frequent codes + rest of each family): 5x cheaper than 57 classes; group masses blended, split inside groups kept from the blend
import sys, os, numpy as np, pandas as pd
from catboost import CatBoostClassifier, Pool
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__))); from common_t2 import *
D, meta, classes, trn, tst, y, folds = load(("feats_ahmed_v1", "feats_ahmed_bss", "feats_ahmed_h2", "feats_ahmed_misc", "feats_ahmed_sb")); out = sys.argv[1]; IT = int(sys.argv[2])
TOP = ("RET632", "RET634", "RET633", "RES761", "REC543", "REC541", "REC5101", "RET635", "RET663"); gl = np.array([c if c in TOP else c[:3] + "_o" for c in classes]); G = sorted(set(gl)); z = np.array([G.index(g) for g in gl])[y]
f = list(dict.fromkeys(meta["feats_v6"] + [c for c in D if c.startswith(("a_", "h_", "x_", "ft_", "sb_"))])); A, T = trn[f].copy(), tst[f].copy(); cats = [c for c in f if str(A[c].dtype) in ("category", "object")]
for X in (A, T):
    for c in cats: X[c] = X[c].astype(object).where(X[c].notna(), "NA").astype(str)
w = trn.groupby("msisdn").msisdn.transform("size").values ** -.5; o = np.zeros((len(y), len(G))); p = np.zeros((len(tst), len(G)))
if os.environ.get("FULL"):
    for k in range(2):
        m = CatBoostClassifier(loss_function="MultiClass", iterations=int(IT * 1.1), learning_rate=.1, depth=6, l2_leaf_reg=8, bootstrap_type="Bernoulli", subsample=.8, max_ctr_complexity=1, one_hot_max_size=4, border_count=64, thread_count=int(os.environ.get("NT", 3)), random_seed=50 + k, verbose=0, allow_writing_files=False)
        p += m.fit(Pool(A, z, cat_features=cats, weight=w)).predict_proba(T) / 2
    np.save(O + f"oof/{out}_groupfull.npy", p); log("FULL refit saved", out); sys.exit()
for k, (a, b) in enumerate(folds):
    m = CatBoostClassifier(loss_function="MultiClass", iterations=IT, learning_rate=.1, depth=6, l2_leaf_reg=8, bootstrap_type="Bernoulli", subsample=.8, max_ctr_complexity=1, one_hot_max_size=4, border_count=64, thread_count=int(os.environ.get("NT", 3)), random_seed=k, verbose=0, allow_writing_files=False)
    m.fit(Pool(A.iloc[a], z[a], cat_features=cats, weight=w[a])); o[b] = m.predict_proba(A.iloc[b]); p += m.predict_proba(T) / 5
    log("fold", k, "group logloss", round(-np.log(o[b, z[b]]).mean(), 4), "| by 100 iters" + str([round(-np.log(q[np.arange(len(b)), z[b]] + 1e-9).mean(), 4) for q in m.staged_predict_proba(A.iloc[b], eval_period=100)]) if k == 0 else "")
np.savez(O + f"oof/{out}_group.npz", o=o, p=p, G=G)
zi = np.array([G.index(g) for g in gl]); M = np.eye(len(G))[zi]
for k_, q in (("oof", o), ("pred", p)): B = np.load(O + f"oof/bl_lgb1_{k_}.npy") + 1e-7; B /= B.sum(1, keepdims=True); R = B / (B @ M)[:, zi] * q[:, zi]; np.save(O + f"oof/{out}_{k_}.npy", R / R.sum(1, keepdims=True))
log("saved", out, "group logloss", round(-np.log(o[np.arange(len(y)), z]).mean(), 4), "| LightGBM blend", round(-np.log((lambda B: (B / B.sum(1, keepdims=True)) @ M)(np.load(O + "oof/bl_lgb1_oof.npy"))[np.arange(len(y)), z]).mean(), 4))
