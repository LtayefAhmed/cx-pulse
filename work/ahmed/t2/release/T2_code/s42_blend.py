# %% s42 — paired blend test: LightGBM set + others on a coarse weight grid, weight picked on the other folds
import sys, numpy as np
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__))); from common_t2 import *
D, meta, classes, trn, tst, y, folds = load(()); i = np.arange(len(y)); f1 = F1W(trn.code.astype(str).values, classes)
g = lambda ts, k: (lambda P: P / P.sum(1, keepdims=True))(np.mean([np.load(O + f"oof/{t}_{k}.npy") for t in ts.split(",")], 0) + 1e-7)
base, other, out = sys.argv[1:4]; A, B = g(base, "oof"), g(other, "oof"); W = np.arange(0, 1.01, .1)
def mix(a, b, w): P = np.exp((1 - w) * np.log(a) + w * np.log(b)); return P / P.sum(1, keepdims=True)
R = [mix(A, B, w) for w in W]; LL = np.stack([-np.log(r[i, y]) for r in R]); Q = np.zeros_like(A); pk = []
for a, b in folds: k = LL[:, a].mean(1).argmin(); pk.append(round(W[k], 1)); Q[b] = R[k][b]
d = -np.log(Q[i, y]) - LL[0]; log(f"{base} {LL[0].mean():.4f} | {other} {LL[-1].mean():.4f} | blend {LL[0].mean()+d.mean():.4f} diff {d.mean():+.4f} (se {d.std()/len(d)**.5:.4f}) w={pk} | raw {f1(A.argmax(1)):.4f} -> {f1(Q.argmax(1)):.4f}")
np.save(O + f"oof/{out}_oof.npy", Q); np.save(O + f"oof/{out}_pred.npy", mix(g(base, "pred"), g(other, "pred"), np.median(pk)))
