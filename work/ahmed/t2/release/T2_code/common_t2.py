# shared helpers for T2 (Ahmed)
import json, time, numpy as np, pandas as pd
from sklearn.model_selection import StratifiedGroupKFold
S = __import__("os").environ["T2_STORE"].rstrip("/") + "/"; O = __import__("os").environ["T2_WORK"].rstrip("/") + "/"
T0 = time.time()
def log(*a): print(f"[{time.time()-T0:6.0f}s]", *a, flush=True)

def load(extra=("feats_ahmed_v1", "feats_ahmed_net", "feats_ahmed_bss", "feats_ahmed_h2")):
    D = pd.read_parquet(S + "t2_feats.parquet")
    meta = json.load(open(S + "t2_meta.json"))
    for e in extra:
        E = pd.read_parquet(O + e + ".parquet")
        assert (E.contact_id.values == D.contact_id.values).all()
        D = pd.concat([D, E.drop(columns="contact_id")], axis=1)
    classes = np.array(meta["classes"])
    trn = D[D.is_test == 0].reset_index(drop=True); tst = D[D.is_test == 1].reset_index(drop=True)
    y = np.searchsorted(classes, trn.y_code.astype(str))
    folds = list(StratifiedGroupKFold(5, shuffle=True, random_state=0).split(trn, y, groups=trn.msisdn))
    return D, meta, classes, trn, tst, y, folds

class F1W:
    """fast weighted F1 over the original codes; predictions given as class indices."""
    def __init__(self, codes_true, classes):
        allc = np.array(sorted(set(codes_true) | set(classes)))
        self.t = np.searchsorted(allc, codes_true); self.cmap = np.searchsorted(allc, classes); self.K = len(allc)
        self.nt = np.bincount(self.t, minlength=self.K)
    def __call__(self, pred_idx, mask=None):
        p = self.cmap[pred_idx]; t = self.t
        if mask is not None: p, t = p[mask], t[mask]
        nt = np.bincount(t, minlength=self.K); np_ = np.bincount(p, minlength=self.K)
        tp = np.bincount(t[p == t], minlength=self.K)
        f1 = np.where(nt + np_ > 0, 2 * tp / np.maximum(nt + np_, 1), 0)
        return float((f1 * nt).sum() / nt.sum())

def tune_w(P, f1, groups_mask, y, idx=None, n_pass=2, minc=100, grid=np.arange(0.5, 2.55, 0.1)):
    """per-segment multiplicative class weights (coordinate ascent, fast top-2 update)."""
    n = len(P); sel = np.zeros(n, bool); sel[np.arange(n) if idx is None else idx] = True
    W = [np.ones(P.shape[1]) for _ in groups_mask]
    seg = np.zeros(n, int)
    for gi, m in enumerate(groups_mask): seg[m] = gi
    def Q_of(W):
        return P * np.vstack(W)[seg]
    Q = Q_of(W); pred = Q.argmax(1); best = f1(pred, sel)
    for _ in range(n_pass):
        for gi, m in enumerate(groups_mask):
            mm = m & sel
            fr = pd.Series(y[mm]).value_counts()
            for k in fr[fr >= minc].index:
                Q = Q_of(W); rows = np.where(m)[0]
                Qo = Q[rows].copy(); Qo[:, k] = -1
                oi = Qo.argmax(1); ov = Qo[np.arange(len(rows)), oi]
                pk = P[rows, k]
                for v in grid:
                    p2 = pred.copy(); p2[rows] = np.where(pk * v > ov, k, oi)
                    s = f1(p2, sel)
                    if s > best + 1e-12: best, W[gi][k], pred = s, v, p2
    return W, best

def apply_w(P, groups_mask, W):
    Q = P.copy()
    for m, w in zip(groups_mask, W): Q[m] *= w
    return Q

def nested_w(P, f1, masks, y, folds):
    """honest estimate: tune weights on 4 folds, predict 5th."""
    pred = np.zeros(len(P), int)
    for a, b in folds:
        W, _ = tune_w(P, f1, masks, y, idx=a)
        pred[b] = apply_w(P[b], [m[b] for m in masks], W).argmax(1)
    return f1(pred)
