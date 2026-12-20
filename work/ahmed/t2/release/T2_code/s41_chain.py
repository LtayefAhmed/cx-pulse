# %% s40 — forward filter over each customer's EARLIER contacts (rule: only information dated before creation_date)
import sys, itertools, numpy as np, pandas as pd
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__))); from common_t2 import *
D, meta, classes, trn, tst, y, folds = load(()); K = len(classes)
f1 = F1W(trn.code.astype(str).values, classes)
tags = sys.argv[1].split(","); out = sys.argv[2]
def get(kind): P = np.mean([np.load(O + f"oof/{t}_{kind}.npy") for t in tags], 0) + 1e-7; return P / P.sum(1, keepdims=True)
def prep(X, file):
    t = pd.to_datetime(pd.read_parquet(S + file).set_index("contact_id").creation_date.loc[X.contact_id]).astype("int64").values // 10**9
    q = pd.DataFrame(dict(m=X.msisdn.values, t=t, i=np.arange(len(X)))).sort_values(["m", "t", "i"])
    u = q.drop_duplicates(["m", "t"], keep="last"); u = u.assign(pi=u.groupby("m").i.shift(), pt=u.groupby("m").t.shift())
    q = q.merge(u[["m", "t", "pi", "pt"]], on=["m", "t"]).sort_values("i"); q["step"] = q.groupby("m").t.rank(method="dense").astype(int)
    pi = q.pi.fillna(-1).astype(int).values; gap = ((q.t - q.pt) / 86400).values
    g = np.where(pi < 0, -1, np.digitize(np.nan_to_num(gap, nan=0), [1, 7, 30]))
    return pi, g, q.step.values, (X["product"].values == "maxbox").astype(int)
A, B = prep(trn, "t2_train.parquet"), prep(tst, "t2_test.parquet")
for nm, (pi, g, st, _), X in [("train", A, trn), ("test", B, tst)]:
    c = X.groupby("msisdn").size()
    log(nm, "contacts/customer mean", round(c.mean(), 3), "share 1/2/3/4+", [round(v, 3) for v in ((c == 1).mean(), (c == 2).mean(), (c == 3).mean(), (c > 3).mean())], "| rows with previous", round((pi >= 0).mean(), 3), "| gap buckets <1d,1-7,7-30,>30", np.round(np.bincount(g[g >= 0], minlength=4) / (g >= 0).sum(), 3).tolist())
pi, g, st, pr = A
for b_ in range(4): r = np.where(g == b_)[0]; log("  same class as previous, gap bucket", b_, round((y[r] == y[pi[r]]).mean(), 3), "n", len(r))
def params(a, m, buckets=True):
    """priors and transitions from labelled customers in rows a only"""
    pri = np.stack([(np.bincount(y[a][pr[a] == s], minlength=K) + .5) / ((pr[a] == s).sum() + .5 * K) for s in (0, 1)])
    r = a[pi[a] >= 0]; T = np.zeros((2, 4, K, K))
    for s in (0, 1):
        rs = r[pr[r] == s]; N0 = np.zeros((K, K)); np.add.at(N0, (y[pi[rs]], y[rs]), 1)
        T0 = (N0 + m * pri[s]) / (N0.sum(1, keepdims=True) + m)
        for b_ in range(4):
            N = np.zeros((K, K)); q = rs[g[rs] == b_]; np.add.at(N, (y[pi[q]], y[q]), 1)
            T[s, b_] = (N + m * T0) / (N.sum(1, keepdims=True) + m) if buckets else T0
    return pri, T
def filt(P, seq, pri, T, lam, tau):
    """final p_t ∝ p_t * (pred_t/prior)^lam, pred_t = alpha_{t-1} T ; alpha = filtered state (tempered by tau)"""
    pi, g, st, pr = seq; al = P.copy()
    for s in range(2, st.max() + 1):
        r = np.where(st == s)[0]; h = al[pi[r]] ** tau; h /= h.sum(1, keepdims=True); pd_ = np.einsum("nj,njk->nk", h, T[pr[r], g[r]])
        q = P[r] * (pd_ / pri[pr[r]]) ** lam; al[r] = q / q.sum(1, keepdims=True)
    return al
P = get("oof"); idx = np.arange(len(y)); l0 = -np.log(P[idx, y]); has = pi >= 0
grid = list(itertools.product([10, 40], [0.1, 0.2, 0.3, 0.45], [0.3, 0.5, 0.8, 1.2]))
def nested(buckets):
    Q = np.zeros_like(P); ch = []; res = {}
    for m, lam, tau in grid:
        R = np.zeros_like(P)
        for a, b in folds:
            pri, T = params(a, m, buckets); full = filt(P, A, pri, T, lam, tau); R[b] = full[b]     # held-out customers: labels never used
        res[m, lam, tau] = R
    for a, b in folds:                                  # hyper-parameters picked on the other folds
        k = min(res, key=lambda z: -np.log(res[z][a, y[a]]).mean()); ch.append(k); Q[b] = res[k][b]
    return Q, ch
for nm, bk in [("single transition", False)]:
    Q, ch = nested(bk); l = -np.log(Q[idx, y]); d = l - l0
    log(f"{nm}: logloss {l0.mean():.4f} -> {l.mean():.4f} diff {d.mean():+.4f} (se {d.std()/len(d)**.5:.4f}; rows with previous {d[has].mean():+.4f}) | raw {f1(P.argmax(1)):.4f} -> {f1(Q.argmax(1)):.4f} | picked (m,lam,tau) {ch}")
k = max(set(ch), key=ch.count); pri, T = params(idx, k[0], False); Pt = filt(get("pred"), B, pri, T, k[1], k[2])
np.save(O + f"oof/{out}_oof.npy", Q); np.save(O + f"oof/{out}_pred.npy", Pt); log("saved", out, k)
