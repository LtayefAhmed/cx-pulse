# %% s49 — specialist for RET632/634/633 (+RES761): trained on those rows only, all input families, blended inside the group's mass; weight nested
import sys, os, warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, lightgbm as lgb
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__))); from common_t2 import *
D, meta, classes, trn, tst, y, folds = load(("feats_ahmed_v1", "feats_ahmed_net", "feats_ahmed_bss", "feats_ahmed_h2", "feats_ahmed_misc", "feats_ahmed_sb", "feats_ahmed_kte")); src, out = sys.argv[1:3]; i = np.arange(len(y)); nt = len(y)
top = [list(classes).index(c) for c in ("RET632", "RET634", "RET633", "RES761")]; z = np.full(nt, -1)
for k, c in enumerate(top): z[y == c] = k
P, Pt = [np.load(O + f"oof/{src}_{k}.npy") + 1e-7 for k in ("oof", "pred")]; P /= P.sum(1, keepdims=True); Pt /= Pt.sum(1, keepdims=True)
fam = {"core": meta["feats_v6"] + [c for c in D if c.startswith(("a_", "h_", "x_", "ft_", "sb_"))]}
fam["ctx"] = fam["core"] + [c for c in D if c[:3] in ("ks_", "kl_", "kz_", "kg_", "ko_", "ke_", "kh_", "kk_")]; fam["vol"] = fam["core"] + [c for c in D if c.startswith(("bg_", "bl_", "bs_"))]; fam["net"] = fam["core"] + [c for c in D if c.startswith(("n_inc", "n4_"))]
Q, Qt = {}, {}
def mix(P, q, w):
    s = P[:, top].sum(1, keepdims=True); r = np.exp((1 - w) * np.log(P[:, top] / s) + w * np.log(q + 1e-9)); R = P.copy(); R[:, top] = s * r / r.sum(1, keepdims=True); return R
def score(nm, q, qt):
    W = np.arange(0, 1.01, .1); R = [mix(P, q, w) for w in W]; LL = np.stack([-np.log(r[i, y]) for r in R]); B = P.copy(); pk = []
    for a, b in folds: k = LL[:, a].mean(1).argmin(); pk.append(round(float(W[k]), 1)); B[b] = R[k][b]
    d = -np.log(B[i, y]) - LL[0]; g = z >= 0; l3 = -np.log(q[g, z[g]]).mean(); pb = P[g][:, top]; lp = -np.log(pb[np.arange(g.sum()), z[g]] / pb.sum(1)).mean()
    log(f"{nm}: logloss inside group: blend {lp:.4f} specialist {l3:.4f} | full blend diff {d.mean():+.4f} (se {d.std()/len(d)**.5:.4f}) w={pk}"); return B, mix(Pt, qt, float(np.median(pk)))
cnt = trn.groupby("msisdn").msisdn.transform("size").values ** -0.5
for nm, f in fam.items():
    f = list(dict.fromkeys(f)); A, T = trn[f].copy(), tst[f].copy()
    for c in [c for c in f if str(A[c].dtype) in ("category", "object")]:
        mp = {k: v for v, k in enumerate(D[c].value_counts().index)}
        for X in (A, T): X[c] = X[c].astype(object).map(mp).astype(float)
    A, T = A.values.astype(np.float32), T.values.astype(np.float32); q = np.zeros((nt, 4)); qt = np.zeros((len(tst), 4))
    for sd in range(2):
        for fi, (a, b) in enumerate([(i, i[:10])] if os.environ.get('FULL') else folds):
            s = a[z[a] >= 0]; p = dict(objective="multiclass", num_class=4, learning_rate=.03, num_leaves=23, min_child_samples=60, feature_fraction=.25, bagging_fraction=.7, bagging_freq=1, lambda_l2=10, num_threads=int(os.environ.get("NT", 3)), verbose=-1, seed=sd, extra_trees=bool(sd))
            m = lgb.train(p, lgb.Dataset(A[s], z[s], weight=cnt[s]), int((450 if sd == 0 else 800) * (1.1 if os.environ.get('FULL') else 1))); q[b] += m.predict(A[b]) / 2; qt += m.predict(T) / 10
    Q[nm], Qt[nm] = q, qt
    if os.environ.get('FULL'): continue
    score(nm, q, qt)
if os.environ.get("FULL"): np.save(O + "oof/spec_full.npy", np.mean(list(Qt.values()), 0) * 5); sys.exit()
np.save(O + "oof/spec_q.npy", np.mean(list(Q.values()), 0)); np.save(O + "oof/spec_qt.npy", np.mean(list(Qt.values()), 0))
B, Bt = score("average of all", np.mean(list(Q.values()), 0), np.mean(list(Qt.values()), 0)); np.save(O + f"oof/{out}_oof.npy", B); np.save(O + f"oof/{out}_pred.npy", Bt)
