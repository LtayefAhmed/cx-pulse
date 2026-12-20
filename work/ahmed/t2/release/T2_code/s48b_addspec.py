# apply the specialist (recovered from s49: log q = log p_src + delta / w, same w in every fold) to another blend; weight nested
import sys, numpy as np
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__))); from common_t2 import *
D, meta, classes, trn, tst, y, folds = load(()); i = np.arange(len(y)); src, sp, w0, new, out = sys.argv[1:6]; w0 = float(w0)
top = [list(classes).index(c) for c in ("RET632", "RET634", "RET633", "RES761")]; g = lambda t, k: (lambda P: P / P.sum(1, keepdims=True))(np.load(O + f"oof/{t}_{k}.npy") + 1e-7)
def q(k): a, b = [np.log(x[:, top] / x[:, top].sum(1, keepdims=True)) for x in (g(src, k), g(sp, k))]; z = a + (b - a) / w0; e = np.exp(z - z.max(1, keepdims=True)); return e / e.sum(1, keepdims=True)
def mix(P, q, w): s = P[:, top].sum(1, keepdims=True); r = np.exp((1 - w) * np.log(P[:, top] / s) + w * np.log(q + 1e-9)); R = P.copy(); R[:, top] = s * r / r.sum(1, keepdims=True); return R
P, qo = g(new, "oof"), q("oof"); W = np.arange(0, 1.01, .1); R = [mix(P, qo, w) for w in W]; LL = np.stack([-np.log(r[i, y]) for r in R]); B = P.copy(); pk = []
for a, b in folds: k = LL[:, a].mean(1).argmin(); pk.append(round(float(W[k]), 1)); B[b] = R[k][b]
d = -np.log(B[i, y]) - LL[0]; log(f"specialist on {new}: diff {d.mean():+.4f} (se {d.std()/len(d)**.5:.4f}) w={pk}"); np.save(O + f"oof/{out}_oof.npy", B); np.save(O + f"oof/{out}_pred.npy", mix(g(new, "pred"), q("pred"), float(np.median(pk))))
