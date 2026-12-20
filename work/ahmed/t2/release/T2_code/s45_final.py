# %% s45 — final stage: logit_k = alpha*log p_k + sum_c beta_c*log(share_ck/prior_k); shares = earlier labelled contacts of OTHER customers (K-fold encoding). One coefficient per context, nested.
import sys, re, numpy as np, pandas as pd
from scipy.optimize import minimize
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__))); from common_t2 import *
D, meta, classes, trn, tst, y, folds = load(("feats_ahmed_kte",)); src, out = sys.argv[1:3]; i = np.arange(len(y))
G = sorted({re.match(r"ks_(R\w+?)_1$", c).group(1) for c in D if re.match(r"ks_(R\w+?)_1$", c)}, key=len); gi = [c if c in G else c[:3] + "_o" for c in classes]
ctx = [("ks", "1"), ("ks", "7"), ("ks", "60"), ("ks", "365"), ("kl", "1"), ("kl", "7"), ("kz", "1"), ("kz", "7"), ("kg", "0.125"), ("kg", "1"), ("ko", "45"), ("ke", "30"), ("kh", "30"), ("kk", "60")]
X, Xt = [np.stack([np.nan_to_num(F[[f"{a}_{g}_{w}" for g in gi]].values.astype(np.float32)) for a, w in ctx], 2) for F in (trn, tst)]
L, Lt = [np.log(np.load(O + f"oof/{src}_{k}.npy") + 1e-7) for k in ("oof", "pred")]
def fit(a, l2=20.0):
    Xa, La, ya = X[a], L[a], y[a]; r = np.arange(len(a))
    def fg(th):
        Z = th[0] * La + Xa @ th[1:]; Z -= Z.max(1, keepdims=True); E = np.exp(Z); s = E.sum(1); Q = E / s[:, None]
        return (np.log(s) - Z[r, ya]).sum() + l2 * (th[1:]**2).sum(), np.r_[(Q * La).sum() - La[r, ya].sum(), np.einsum("nk,nkc->c", Q, Xa) - Xa[r, ya].sum(0) + 2 * l2 * th[1:]]
    return minimize(fg, np.r_[1.0, np.zeros(len(ctx))], jac=True, method="L-BFGS-B", options=dict(maxiter=50)).x
def ap(L_, X_, th): Z = th[0] * L_ + X_ @ th[1:]; Z -= Z.max(1, keepdims=True); E = np.exp(Z); return E / E.sum(1, keepdims=True)
Q = np.zeros_like(L)
for a, b in folds: Q[b] = ap(L[b], X[b], fit(a))
th = fit(i); np.save(O + f"oof/{out}_oof.npy", Q); np.save(O + f"oof/{out}_pred.npy", ap(Lt, Xt, th)); log("saved", out, "| alpha", round(th[0], 3), {f"{a}{w}": round(v, 2) for (a, w), v in zip(ctx, th[1:])})
