# %% s31 — submission from saved probabilities with expected-F1 decoding (no class weights)
import sys, os, argparse, numpy as np, pandas as pd
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__))); from common_t2 import *
ap = argparse.ArgumentParser(); ap.add_argument("--tags", required=True); ap.add_argument("--version", required=True)
ap.add_argument("--wts", default=""); ap.add_argument("--note", default=""); ap.add_argument("--write", type=int, default=1); args = ap.parse_args()
D, meta, classes, trn, tst, y, folds = load(())
f1 = F1W(trn.code.astype(str).values, classes); tags = args.tags.split(",")
w = np.array([float(x) for x in args.wts.split(",")] if args.wts else [1.0] * len(tags)); w /= w.sum()
def get(kind):
    P = sum(a * np.load(O + f"oof/{t}_{kind}.npy") for t, a in zip(tags, w)); return P / P.sum(1, keepdims=True)
def ef1(P, it=30):
    n = P.sum(0); pr = P.argmax(1)
    for s in range(it):
        m = np.bincount(pr, minlength=P.shape[1]).astype(float); tp = np.bincount(pr, weights=P[np.arange(len(P)), pr], minlength=P.shape[1])
        den = n + m + 1e-9; new = (2 * n * P / den - 2 * n * tp / den**2).argmax(1)
        new = np.where(np.random.default_rng(s).random(len(pr)) < 0.5, new, pr)
        if (new == pr).all(): break
        pr = new
    return pr
def coefs(P):
    """EF1 class constants (scale-free) from out-of-fold TRAIN probabilities; a row is then decoded on its own"""
    pr = ef1(P); n = P.sum(0); m = np.bincount(pr, minlength=P.shape[1]); tp = np.bincount(pr, weights=P[np.arange(len(P)), pr], minlength=P.shape[1]); den = n + m + 1e-9
    return 2 * n / den, 2 * n * tp / den**2
dec = lambda P, c: (P * c[0] - c[1]).argmax(1)
oof, pred = get("oof"), get("pred"); po = np.zeros(len(oof), int); pbatch = po.copy()
for a, b in folds: po[b] = dec(oof[b], coefs(oof[a])); pbatch[b] = ef1(oof[b])
print(f"EF1 batch totals (old) {f1(pbatch):.4f} | EF1 frozen on train OOF (new) {f1(po):.4f}"); cf = coefs(oof)
ll = -np.log(oof[np.arange(len(y)), y] + 1e-12).mean(); s = f1(po); per = [round(f1(po, np.isin(np.arange(len(y)), b)), 4) for _, b in folds]
print(f"OOF logloss {ll:.4f} | raw {f1(oof.argmax(1)):.4f} | EF1 decoded by fold {s:.4f} | folds {per}")
if args.write:
    lab = pd.Series(classes[dec(pred, cf)]).astype(str).str.strip()
    sample = pd.read_parquet(S + "t2_sample.parquet"); valid = set(pd.read_parquet(S + "t2_typologies.parquet").code.astype(str).str.split("-").str[0].str.strip())
    sub = pd.DataFrame({"contact_id": tst.contact_id.values, "typologie": lab.values})
    assert len(sub) == len(sample) and set(sub.contact_id) == set(sample.contact_id) and sub.contact_id.is_unique
    assert sub.typologie.notna().all() and sub.typologie.isin(valid).all() and list(sub.columns) == list(sample.columns)
    out = O + f"submissions/t2_{args.version}.csv"; assert not os.path.exists(out), "version exists"
    sub.set_index("contact_id").loc[sample.contact_id].reset_index().to_csv(out, index=False)
    sh = lambda i: pd.Series(classes[i]).value_counts(normalize=True).head(7).round(3).to_dict()
    print("CHECKS OK rows", len(sub), "|", out); print("test shares", sh(dec(pred, cf))); print("oof shares ", sh(po))
    if not os.path.exists(O + "submissions/log_ef1.csv"): open(O + "submissions/log_ef1.csv", "w").write("version,tags,logloss,oof_raw,oof_ef1,file,note\n")
    open(O + "submissions/log_ef1.csv", "a").write(f"{args.version},{'|'.join(tags)},{ll:.4f},{f1(oof.argmax(1)):.4f},{s:.4f},{out},{args.note}\n")
