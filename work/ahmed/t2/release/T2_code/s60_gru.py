# %% s60 — GRU over strictly earlier contacts + monthly BSS up to M-1 + tabular block; softmax + family head. Same folds.
# 'autre' typologies are NOT used: blank for every test customer. No same-second sibling info unless --sib 1.
import sys, os, argparse, numpy as np, pandas as pd, torch, torch.nn as nn
from sklearn.preprocessing import QuantileTransformer
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__))); from common_t2 import *
ap = argparse.ArgumentParser(); ap.add_argument("--tag", required=True); ap.add_argument("--seeds", type=int, default=3); ap.add_argument("--sib", type=int, default=0)
ap.add_argument("--arch", default="gru"); ap.add_argument("--full", type=int, default=0); ap.add_argument("--net", type=int, default=0); ap.add_argument("--sb", type=int, default=0); ap.add_argument("--drop", type=float, default=0.4); ap.add_argument("--seed0", type=int, default=0); ap.add_argument("--epochs", type=int, default=10); ap.add_argument("--d", type=int, default=96); ap.add_argument("--nfold", type=int, default=5); args = ap.parse_args()
torch.set_num_threads(int(os.environ.get("NT", 3)))
D, meta, classes, trn, tst, y, folds = load(("feats_ahmed_v1", "feats_ahmed_bss", "feats_ahmed_h2", "feats_ahmed_misc", "feats_ahmed_sb"))
f1 = F1W(trn.code.astype(str).values, classes); A = pd.concat([trn, tst], ignore_index=True); n, ntr, K = len(A), len(trn), len(classes)
raw = pd.concat([pd.read_parquet(S + "t2_train.parquet"), pd.read_parquet(S + "t2_test.parquet")]).set_index("contact_id").loc[A.contact_id].reset_index()
cd = pd.to_datetime(raw.creation_date); ts = (cd.astype("int64") // 10**9).values
# --- (a) earlier contacts, one step per (customer, second)
r = pd.concat([pd.read_parquet(S + "rec_mob.parquet").assign(mx=0), pd.read_parquet(S + "rec_max.parquet").assign(mx=1)]).drop_duplicates("contact_id")
t = pd.to_datetime(r.creation_date); r["t"] = t.astype("int64") // 10**9; r["t2"] = r.contact_id.isin(set(A.contact_id)).astype(int)
r["lag"] = ((r.mois_crm // 100 - t.dt.year) * 12 + r.mois_crm % 100 - t.dt.month).clip(0, 3); r["site"] = r.site_mentionne.notna().astype(int); r["multi"] = pd.to_numeric(r.plusieurs_lignes, errors="coerce").fillna(0)
g = r.groupby(["msisdn", "t"]).agg(t2=("t2", "max"), nrow=("t2", "size"), site=("site", "max"), multi=("multi", "max"), mx=("mx", "max")).reset_index().sort_values(["msisdn", "t"])
h = pd.to_datetime(g.t, unit="s"); hr = (h.dt.hour + h.dt.minute / 60) / 24 * 2 * np.pi; dw = h.dt.dayofweek / 7 * 2 * np.pi
V = np.c_[g.t2, np.log1p(g.nrow), g.site, g.multi, g.mx, np.sin(hr), np.cos(hr), np.sin(dw), np.cos(dw)].astype(np.float32)
code = {m: i for i, m in enumerate(g.msisdn.unique())}; gk = g.msisdn.map(code).values.astype(np.int64) * 10**10 + g.t.values
ck = raw.msisdn.map(code).values.astype(np.int64); hi = np.searchsorted(gk, ck * 10**10 + ts, "left"); lo = np.searchsorted(gk, ck * 10**10, "left")
L = 16; ix = hi[:, None] - np.arange(L, 0, -1)[None]; ok = ix >= lo[:, None]; ix = np.where(ok, ix, 0)
gt = g.t.values[ix]; nx = np.c_[gt[:, 1:], ts]; lg = lambda s: np.log1p(np.maximum(s, 0) / 3600) / 5
CS = np.concatenate([V[ix], lg(ts[:, None] - gt)[..., None], lg(nx - gt)[..., None], np.ones((n, L, 1))], 2).astype(np.float32) * ok[..., None]
assert (gt[ok] < np.repeat(ts[:, None], L, 1)[ok]).all(), "history must be strictly earlier"
# --- (b) BSS months M-9..M-1
import pyarrow.parquet as pq
drop = {"month", "msisdn", "offer_name", "type_offre", "ligne_pdt", "prgname", "contract_status", "localisation", "site", "entity_name", "entity_type_name"}
B = []
for p in ("mob", "max"):
    b = pd.read_parquet(S + f"bss_{p}.parquet"); b = b[b.msisdn.isin(code)].drop_duplicates(["msisdn", "month"]); num = [c for c in b.columns if c not in drop]
    X = b[num].apply(pd.to_numeric, errors="coerce"); X = np.sign(X) * np.log1p(X.abs()); X["susp"] = b.contract_status.astype(str).str.lower().eq("s").astype(float)
    Z = X.groupby(b.month.values); X = ((X - Z.transform("mean")) / (Z.transform("std") + 1e-3)).clip(-5, 5); X["k"] = b.msisdn.map(code).values; X["mm"] = b.month.values % 100; B.append(X)
B = pd.concat(B).drop_duplicates(["k", "mm"]); nc = [c for c in B.columns if c not in ("k", "mm")]; cube = np.full((len(code), 13, len(nc)), np.nan, np.float32); cube[B.k.values.astype(int), B.mm.values.astype(int)] = B[nc].values
M = cd.dt.month.values; W = 9; mi = M[:, None] - np.arange(W, 0, -1)[None]; okm = mi >= 1; BS = cube[ck[:, None], np.where(okm, mi, 0)]; BS[~okm] = np.nan
BS = np.concatenate([np.nan_to_num(BS), np.isnan(BS[:, :, :1]).astype(np.float32)], 2)
# --- (b2) site, 14 days strictly before the contact day: 4G/5G daily KPIs (z-score per day across sites) + incidents active that day
KS = torch.zeros(n, 1, 1)
if args.net:
    bs_ = pd.concat([pd.read_parquet(S + f"bss_{p}.parquet", columns=["msisdn", "month", "site"]) for p in ("mob", "max")]).drop_duplicates(["msisdn", "month"])
    st = raw.site_mentionne.fillna(pd.DataFrame(dict(msisdn=raw.msisdn, month=202600 + M - 1)).merge(bs_, on=["msisdn", "month"], how="left").site)
    sc = {v: i + 1 for i, v in enumerate(st.dropna().unique())}; day0 = pd.Timestamp("2025-12-15"); nd = 400; cubes = []
    for f_ in ("site_day_4g", "site_day_5g"):
        k = pd.read_parquet(S + f_ + ".parquet"); k = k[k.site_code.isin(sc) & (pd.to_datetime(k.date) >= day0) & (pd.to_datetime(k.date) < day0 + pd.Timedelta(days=nd))]; ch = [c for c in k if c not in ("site_code", "date")]; z = k[ch].astype(float); z = np.sign(z) * np.log1p(z.abs()); G_ = z.groupby(k.date)
        z = ((z - G_.transform("mean")) / (G_.transform("std") + 1e-3)).clip(-5, 5); c_ = np.full((len(sc) + 1, nd, len(ch)), np.nan, np.float32); di = (pd.to_datetime(k.date) - day0).dt.days.values; c_[k.site_code.map(sc).values, di] = z.values; cubes.append(c_)
    inc = pd.read_parquet(S + "inc_sites.parquet"); inc = inc[inc.site_code.isin(sc)]; ic = np.zeros((len(sc) + 1, nd, 2), np.float32)
    for s_, a0, a1 in zip(inc.site_code.map(sc), (pd.to_datetime(inc.date_debut) - day0).dt.days, (pd.to_datetime(inc.date_fin) - day0).dt.days.fillna(-1)):
        if 0 <= a0 < nd: ic[s_, a0, 0] += 1; ic[s_, a0:int(min(max(a1, a0), a0 + 14)) + 1, 1] += 1
    sx = st.map(sc).fillna(0).astype(int).values; dx = (cd.dt.normalize() - day0).dt.days.values[:, None] - np.arange(14, 0, -1)[None]        # day-14 .. day-1
    k4 = np.concatenate([c_[sx[:, None], dx] for c_ in cubes], 2); KS = np.concatenate([np.nan_to_num(k4), np.isnan(k4[:, :, :1]), np.isnan(k4[:, :, -1:]), ic[sx[:, None], dx]], 2).astype(np.float32); KS = torch.as_tensor(KS); log("site seq", tuple(KS.shape), "| rows with 4G KPI", round(float((~np.isnan(k4[:, :, 0])).any(1).mean()), 3))
# --- (c) tabular
feats = [c for c in meta["feats_v6"] if args.sib or not c.startswith("sib_")] + [c for c in A.columns if c.startswith(("a_", "h_", "x_", "ft_") + (("sb_",) if args.sb else ()))]; feats = list(dict.fromkeys(feats))
cats = [c for c in feats if str(A[c].dtype) in ("category", "object")]; nums = [c for c in feats if c not in cats]
N = A[nums].astype(float).replace([np.inf, -np.inf], np.nan); q = QuantileTransformer(output_distribution="normal", n_quantiles=500, subsample=60000, random_state=0).fit_transform(N)
miss = N.isna(); keep = ~miss.T.duplicated().values & (miss.mean() > .01).values; TB = np.c_[np.nan_to_num(q).clip(-4, 4) / 1.5, miss.values[:, keep]].astype(np.float32)
CT = []; sizes = []
for s in [A[c] for c in cats] + [A.hour, A.dow, A.month, A.ft_zone]:
    vc = s.astype(object).value_counts(); m_ = {k: i + 1 for i, k in enumerate(vc[vc >= 20].index)}; CT.append(s.astype(object).map(m_).fillna(0).astype(int).values); sizes.append(len(m_) + 1)
CT = np.stack(CT, 1); fam = np.array([{"RET": 0, "REC": 1, "RES": 2}[c[:3]] for c in classes]); T = torch.as_tensor
CS, BS, TB, CT, Y, Fy = T(CS), T(BS), T(TB), T(CT), T(y.astype(np.int64)), T(fam[y]); hl = T(np.maximum(ok.sum(1), 1)); cnt = trn.groupby("msisdn").msisdn.transform("size").values; wt = T((cnt ** -0.5).astype(np.float32))
log("contact seq", tuple(CS.shape), "| bss seq", tuple(BS.shape), "| tabular", tuple(TB.shape), "| cats", sizes)
class Net(nn.Module):
    def __init__(s, d):
        super().__init__(); mk = lambda c: nn.Sequential(nn.Linear(c, d), nn.LayerNorm(d), nn.GELU(), nn.Dropout(0.1))
        s.i1, s.i2 = mk(CS.shape[2]), mk(BS.shape[2]); s.i3 = mk(KS.shape[2]); s.g3 = nn.GRU(d, d // 2, batch_first=True); s.g1, s.g2 = nn.GRU(d, d, batch_first=True), nn.GRU(d, d, batch_first=True)
        s.e = nn.ModuleList([nn.Embedding(k, min(12, 2 + k // 3)) for k in sizes]); ed = sum(e.embedding_dim for e in s.e)
        s.t = nn.Sequential(nn.Dropout(0.1), nn.Linear(TB.shape[1] + ed, 2 * d), nn.LayerNorm(2 * d), nn.GELU(), nn.Dropout(0.3))
        s.h = nn.Sequential(nn.Linear(4 * d + d // 2, 2 * d), nn.LayerNorm(2 * d), nn.GELU(), nn.Dropout(args.drop)); s.o, s.f = nn.Linear(2 * d, K), nn.Linear(2 * d, 3)
    def forward(s, i):
        a = s.g1(s.i1(CS[i]))[0][:, -1]; a = a * (CS[i][:, -1, -1:] > 0); b = s.g2(s.i2(BS[i]))[0][:, -1]
        c = s.g3(s.i3(KS[i]))[0][:, -1]; z = s.h(torch.cat([a, b, c, s.t(torch.cat([TB[i]] + [e(CT[i, j]) for j, e in enumerate(s.e)], 1))], 1)); return s.o(z), s.f(z)
class TF(nn.Module):
    """transformer over [current contact token, earlier contacts, BSS months]; tabular token via a gated residual MLP"""
    def __init__(s, d):
        super().__init__(); s.i1, s.i2 = nn.Linear(CS.shape[2], d), nn.Linear(BS.shape[2], d); s.p1, s.p2 = nn.Parameter(torch.randn(1, 16, d) * .02), nn.Parameter(torch.randn(1, 9, d) * .02)
        s.e = nn.ModuleList([nn.Embedding(k, min(12, 2 + k // 3)) for k in sizes]); ed = sum(e.embedding_dim for e in s.e); w = 3 * d
        s.t0 = nn.Sequential(nn.Dropout(.1), nn.Linear(TB.shape[1] + ed, w)); s.r = nn.ModuleList([nn.Sequential(nn.LayerNorm(w), nn.Linear(w, w), nn.SiLU(), nn.Dropout(.3), nn.Linear(w, w), nn.Dropout(.1)) for _ in range(2)]); s.q = nn.Linear(w, d)
        s.enc = nn.TransformerEncoder(nn.TransformerEncoderLayer(d, 4, 2 * d, .2, "gelu", batch_first=True, norm_first=True), 2, enable_nested_tensor=False); s.n = nn.LayerNorm(w + d); s.dr = nn.Dropout(args.drop); s.o, s.f = nn.Linear(w + d, K), nn.Linear(w + d, 3)
    def forward(s, i):
        h = s.t0(torch.cat([TB[i]] + [e(CT[i, j]) for j, e in enumerate(s.e)], 1))
        for m in s.r: h = h + m(h)
        x = torch.cat([s.q(h)[:, None], s.i1(CS[i]) + s.p1, s.i2(BS[i]) + s.p2], 1); pad = torch.cat([torch.zeros(len(i), 1, dtype=torch.bool), CS[i][:, :, -1] == 0, torch.zeros(len(i), 9, dtype=torch.bool)], 1)
        z = s.dr(s.n(torch.cat([h, s.enc(x, src_key_padding_mask=pad)[:, 0]], 1))); return s.o(z), s.f(z)
oof = np.zeros((ntr, K)); pred = np.zeros((n - ntr, K)); curve = np.zeros(args.epochs); fl = [(np.arange(ntr), folds[0][1])] if args.full else folds[:args.nfold]   # full: refit on every training customer, test predictions only
for sd in range(args.seed0, args.seed0 + args.seeds):
    for fi, (a, b) in enumerate(fl):
        torch.manual_seed(100 * sd + fi); net = (TF if args.arch == "tf" else Net)(args.d); a_, b_ = T(a), T(b); bs = 512; steps = len(a) // bs
        opt = torch.optim.AdamW(net.parameters(), lr=2e-3, weight_decay=0.03); sch = torch.optim.lr_scheduler.OneCycleLR(opt, 3e-3, total_steps=steps * args.epochs, pct_start=0.2)
        def infer(i):
            net.eval()
            with torch.no_grad(): return np.concatenate([torch.softmax(net(q)[0], 1).numpy() for q in i.split(4096)])
        for ep in range(args.epochs):
            net.train(); pm = a_[torch.randperm(len(a))]
            for k in range(steps):
                q_ = pm[k * bs:(k + 1) * bs]; o, fo = net(q_); w = wt[q_] / wt[q_].sum()
                ls = (nn.functional.cross_entropy(o, Y[q_], reduction="none", label_smoothing=0.02) * w).sum() + 0.3 * (nn.functional.cross_entropy(fo, Fy[q_], reduction="none") * w).sum()
                opt.zero_grad(); ls.backward(); nn.utils.clip_grad_norm_(net.parameters(), 1.0); opt.step(); sch.step()
            if sd == args.seed0: curve[ep] += -np.log(infer(b_)[np.arange(len(b)), y[b]] + 1e-9).mean() / len(fl)
        oof[b] += infer(b_) / args.seeds; pred += infer(torch.arange(ntr, n)) / (len(fl) * args.seeds)
    log("seed", sd, "done", "| logloss by epoch (seed 0, diagnostic only; last epoch is always used)" + str(np.round(curve, 3).tolist()) if sd == args.seed0 else "")
if args.full: np.save(O + f"oof/{args.tag}_full.npy", pred); log("FULL refit saved", args.tag); sys.exit()
v = np.concatenate([b for _, b in fl]); ll = -np.log(oof[v, y[v]] + 1e-12); msk = np.zeros(ntr, bool); msk[v] = True
log(f"GRU {args.tag}: logloss {ll.mean():.4f} | raw {f1(oof.argmax(1), msk):.4f}")
if args.nfold == 5: np.save(O + f"oof/{args.tag}_oof.npy", oof); np.save(O + f"oof/{args.tag}_pred.npy", pred)
