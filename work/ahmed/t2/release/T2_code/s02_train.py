# %% s02 — LightGBM multiclass, grouped 5-fold OOF, honest (nested) class-weight estimate
import sys, argparse, numpy as np, pandas as pd, lightgbm as lgb
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__))); from common_t2 import *
ap = argparse.ArgumentParser()
ap.add_argument("--tag", required=True); ap.add_argument("--sets", default="v6")
ap.add_argument("--seeds", type=int, default=1); ap.add_argument("--lr", type=float, default=0.04)
ap.add_argument("--leaves", type=int, default=31); ap.add_argument("--mcs", type=int, default=100)
ap.add_argument("--ff", type=float, default=0.5); ap.add_argument("--drop", default=""); ap.add_argument("--seed0", type=int, default=0); ap.add_argument("--prod", default="")
args = ap.parse_args()
D, meta, classes, trn, tst, y, folds = load()
f1 = F1W(trn.code.astype(str).values, classes)
feats = []
for s in args.sets.split("+"):
    if s == "v6": feats += meta["feats_v6"]
    elif s == "pc": feats += meta["pc_feats"]
    elif s == "site": feats += ["site_cat"]
    else: feats += [c for c in D.columns if c.startswith(s + "_")]   # prefixes a, bg, bl, bs, dg, dl, ds
for d in [x for x in args.drop.split(",") if x]:
    feats = [f for f in feats if not f.startswith(d)]
feats = list(dict.fromkeys(feats))
log(args.tag, "| n feats", len(feats), "| classes", len(classes))
params = dict(objective="multiclass", num_class=len(classes), learning_rate=args.lr, num_leaves=args.leaves,
              min_child_samples=args.mcs, feature_fraction=args.ff, lambda_l2=5.0, num_threads=int(__import__("os").environ.get("NT", 3)), verbose=-1,
              bagging_fraction=0.85, bagging_freq=1)
oof = np.zeros((len(trn), len(classes))); pred = np.zeros((len(tst), len(classes)))
for sd in range(args.seed0, args.seed0 + args.seeds):
    p = dict(params, seed=sd, feature_fraction_seed=sd, bagging_seed=sd)
    if __import__("os").environ.get("FULL"):      # refit on every training customer, fixed rounds, test predictions only
        pred += lgb.train(p, lgb.Dataset(trn[feats], y), int(__import__("os").environ["FULL"])).predict(tst[feats]) / args.seeds; continue
    for f, (a, b) in enumerate(folds):
        if args.prod:
            a = a[(trn["product"].values[a] == args.prod)]; b = b[(trn["product"].values[b] == args.prod)]
        m = lgb.train(p, lgb.Dataset(trn.loc[a, feats], y[a]), 5000,
                      valid_sets=[lgb.Dataset(trn.loc[b, feats], y[b])],
                      callbacks=[lgb.early_stopping(100, verbose=False)])
        oof[b] += m.predict(trn.loc[b, feats], num_iteration=m.best_iteration) / args.seeds
        pt = m.predict(tst[feats], num_iteration=m.best_iteration) / (5 * args.seeds)
        if args.prod: pt[(tst["product"].values != args.prod)] = 0
        pred += pt
        log(f"seed {sd} fold {f} iters {m.best_iteration}")
if __import__("os").environ.get("FULL"): np.save(O + f"oof/{args.tag}_full.npy", pred); log("FULL refit saved", args.tag); sys.exit(0)
np.save(O + f"oof/{args.tag}_oof.npy", oof)
np.save(O + f"oof/{args.tag}_pred.npy", pred)
if args.prod: sys.exit(0)
mx = (trn["product"] == "maxbox").values
masks = [mx, ~mx]
raw = f1(oof.argmax(1)); _, insample = tune_w(oof, f1, masks, y); honest = nested_w(oof, f1, masks, y, folds)
ll = -np.mean(np.log(oof[np.arange(len(y)), y] + 1e-12))
log(f"RESULT {args.tag}: raw {raw:.4f} | w(in-sample) {insample:.4f} | w(nested) {honest:.4f} | logloss {ll:.4f} | maxbox raw {f1(oof.argmax(1), mx):.4f} | mobile raw {f1(oof.argmax(1), ~mx):.4f}")
imp = pd.Series(m.feature_importance("gain"), index=feats); imp = (imp / imp.sum() * 100).sort_values(ascending=False)
print("top gain:", imp.head(25).round(1).to_dict())
with open(O + "logs/results.csv", "a") as fh:
    fh.write(f"{args.tag},{args.sets},{args.drop},{args.seeds},{args.lr},{args.leaves},{args.mcs},{args.ff},{raw:.4f},{insample:.4f},{honest:.4f},{ll:.4f}\n")
