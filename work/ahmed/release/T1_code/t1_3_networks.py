# %% [markdown]
# # T1 · clean networks — GRU, Transformer, relative GRU on the monthly BSS sequence
#
# Reads only the BSS history (test customers stop in September 2026) and the October labels of the TRAINING customers.
# No SmartCare session file is opened. Writes store/t1_{gru,tfm,rel}_{val,test}.parquet, used by t1_4_submit.py.
# SMOKE=1 runs one epoch and one seed into store/smoke/ to check the script quickly.

# %%
import time, warnings, os, shutil
from pathlib import Path
import numpy as np
import pandas as pd
import lightgbm as lgb
from catboost import CatBoostClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score as AP
from sklearn.model_selection import StratifiedKFold

warnings.filterwarnings("ignore")
t0 = time.time()
def log(*a):
    print(f"[{time.time() - t0:6.0f}s]", *a, flush=True)

WORK = Path(os.environ.get("T1_WORK", Path.home() / "cx-pulse/work/ahmed"))
STORE, SUB = WORK / "store", WORK / "submissions"
NJ = os.cpu_count() or 4
GPU = shutil.which("nvidia-smi") is not None
VERSION = "clean_nets"
S1 = "oct_v5"

hist = pd.read_parquet(STORE / "t1_bss_history.parquet")
train = pd.read_parquet(STORE / "t1_train.parquet")
test = pd.read_parquet(STORE / "t1_test.parquet")
for d in (hist, train, test):
    d["msisdn"] = d["msisdn"].astype(str)
rd = lambda n: pd.read_parquet(STORE / n).assign(msisdn=lambda d: d.msisdn.astype(str))
s1v = rd(f"t1_{S1}_val.parquet").set_index("msisdn")["pred"]
s1t = rd(f"t1_{S1}_test.parquet").set_index("msisdn")["pred"]
SMOKE = os.environ.get("SMOKE") == "1"
OUT = STORE / "smoke" if SMOKE else STORE
OUT.mkdir(exist_ok=True)

# --- C: raw September BSS
ym = pd.to_numeric(hist["month"].astype(str).str.replace(r"\D", "", regex=True).str[:6], errors="coerce")
hist["mi"] = (ym // 100 - 2026) * 12 + ym % 100 - 1
hist = hist[hist["mi"].between(0, 9)].sort_values(["msisdn", "mi"]).drop_duplicates(["msisdn", "mi"], keep="last")
RAW = ["life_time", "flag_30", "total_usage_data", "total_others", "total_recharge", "incoming_contacts",
       "total_in", "usage_voix", "revenu_total"]
for c in RAW:
    hist[c] = pd.to_numeric(hist[c], errors="coerce")
hist["st_s"] = hist["contract_status"].astype(str).str.strip().str.lower().str[:1].eq("s").astype(float)
w = hist[hist["mi"].between(5, 8)].pivot_table(index="msisdn", columns="mi", values=RAW + ["st_s"])
FC = pd.DataFrame(index=w.index)
for c in RAW:
    FC[f"bss_{c}_sep"] = w[(c, 8)]
    FC[f"bss_{c}_aug"] = w[(c, 7)]
    FC[f"bss_{c}_r"] = w[(c, 8)] / (w[[(c, 5), (c, 6), (c, 7)]].mean(1).abs() + 1e-6)
FC["bss_st_s_4m"] = w["st_s"].sum(1)
FC = FC.astype("float32")

# --- D: point-of-sale / cohort (from v6)
prod = pd.concat([train.set_index("msisdn")["ligne_pdt"], test.set_index("msisdn")["ligne_pdt"]]).astype(str)
hist["is_mob"] = hist["msisdn"].map(prod).fillna(hist["ligne_pdt"].astype(str)).str.lower().str.startswith("mob")
for c in ("churn_mobile", "churn_max"):
    hist[c] = pd.to_numeric(hist[c], errors="coerce")
hist["lab"] = np.where(hist["is_mob"], hist["churn_mobile"], hist["churn_max"])
hist["lab"] = hist["lab"].fillna(0)
st = hist["contract_status"].astype(str).str.strip().str.lower().str[:1]
hist["elig"] = np.where(hist["is_mob"], hist["flag_30"] == 1, st == "a")
nxt = hist.groupby("msisdn")[["mi", "lab"]].shift(-1)
hist["lab_next"] = nxt["lab"].where(nxt["mi"] == hist["mi"] + 1)
hist["pdv"] = hist["entity_name"].astype(str)
hist["act"] = (hist["mi"] - hist["life_time"]).round()
cur = hist[hist["mi"] == 8].set_index("msisdn")
past = hist[hist["mi"].between(5, 7) & hist["elig"] & hist["lab_next"].notna()]
FD = pd.DataFrame(index=cur.index)
k2 = pd.MultiIndex.from_arrays([cur["is_mob"], cur["pdv"]])
k3 = pd.MultiIndex.from_arrays([cur["is_mob"], cur["pdv"], cur["act"]])
g = past.groupby(["is_mob", "pdv"])["lab_next"].agg(["mean", "size"])
FD["pdv_ch3"], FD["pdv_n3"] = g["mean"].reindex(k2).to_numpy(), g["size"].reindex(k2).to_numpy()
g = cur.groupby(["is_mob", "pdv", "act"]).agg(n=("lab", "size"), f30=("flag_30", "mean"), lab=("lab", "mean"))
for c in g:
    FD[f"coh_{c}"] = g[c].reindex(k3).to_numpy()
FD = FD.astype("float32")


# --- E: all remaining BSS columns (September, August, ratio vs May–July) + changes Aug → Sep
EXTRA = ["flag_facturation", "outgoing_contacts", "total_contacts", "outgoing_messages", "incoming_messages",
         "total_option", "total_sos", "total_bonus", "total_transfert", "total_forfait", "revenu_op_voix",
         "revenu_op_data", "revenu_op_2en1", "montant_remb_sos_data", "montant_remb_sos_voix", "montant_remb_sos_2en1",
         "montant_achat_sos_data", "montant_achat_sos_voix", "montant_achat_sos_2en1", "rev_data", "total_rev_rbt",
         "revenu_conso", "total_rev_api", "total_rev_vas", "contrat_change"]
for c in EXTRA:
    hist[c] = pd.to_numeric(hist[c], errors="coerce")
w2 = hist[hist["mi"].between(5, 8)].pivot_table(index="msisdn", columns="mi", values=EXTRA)
FE = pd.DataFrame(index=w2.index)
for c in EXTRA:
    if (c, 8) not in w2:
        continue
    FE[f"bx_{c}_sep"] = w2[(c, 8)]
    if (c, 7) in w2:
        FE[f"bx_{c}_aug"] = w2[(c, 7)]
    prev = [k for k in ((c, 5), (c, 6), (c, 7)) if k in w2]
    if prev:
        FE[f"bx_{c}_r"] = w2[(c, 8)] / (w2[prev].mean(1).abs() + 1e-6)
FE["bx_cc_4m"] = w2["contrat_change"].sum(1) if "contrat_change" in w2 else np.nan
for c in ("total_usage_data", "usage_voix", "total_recharge", "flag_30"):
    FE[f"bx_{c}_zero4m"] = (w[c].fillna(0) == 0).sum(1).reindex(FE.index)
prv = hist[hist["mi"] == 7].set_index("msisdn")
for c in ("offer_name", "prgname", "type_offre", "entity_name", "site", "localisation"):
    a, b = cur[c].astype(str), prv[c].astype(str).reindex(cur.index)
    FE[f"bx_chg_{c}"] = pd.Series(np.where(b.isna(), np.nan, (a != b).astype(float)), index=cur.index).reindex(FE.index)
for c, nm in (("offer_name", "bss_offer_code"), ("prgname", "bss_prg_code")):
    v = cur[c].astype(str)
    vc = v.value_counts()
    keep = vc[vc >= 30].index
    FE[nm] = pd.Series(pd.Categorical(np.where(v.isin(keep), v, "rare")).codes, index=cur.index).reindex(FE.index)
    FE[nm.replace("code", "freq")] = v.map(vc).astype(float).reindex(FE.index)
FE = FE.astype("float32")
log(f"E · extra BSS features: {FE.shape[1]}")


# %% [markdown]
# ## 2 · Sequence tensor

# %%
import torch, torch.nn as nn
DEV = "cuda" if torch.cuda.is_available() else "cpu"
SEQ = RAW + EXTRA + ["churn_mobile", "churn_max"]
ids = pd.Index(pd.concat([train["msisdn"], test["msisdn"]]).unique())
h = hist[hist["mi"].between(0, 8) & hist["msisdn"].isin(ids)].copy()
h["mi"] = h["mi"].astype(int)
h["elig"] = np.asarray(h["elig"], dtype=float)
stl = h["contract_status"].astype(str).str.strip().str.lower().str[:1]
for k in "asd":
    h[f"st_{k}1"] = (stl == k).astype(float)
FLAGS = ["elig", "st_a1", "st_s1", "st_d1", "flag_30", "churn_mobile", "churn_max"]
Z = h[SEQ].astype("float64")
Z = np.sign(Z) * np.log1p(Z.abs())
gk = [h["mi"], h["is_mob"]]
Z = ((Z - Z.groupby(gk).transform("mean")) / (Z.groupby(gk).transform("std") + 1e-3)).clip(-6, 6)
CH = np.concatenate([Z.fillna(0).to_numpy("float32"), Z.isna().to_numpy("float32"),
                     h[FLAGS].fillna(0).to_numpy("float32"), np.ones((len(h), 1), "float32")], 1)
ci = ids.get_indexer(h["msisdn"])
L = 8
T3 = np.zeros((len(ids), L + 8, CH.shape[1]), "float32")           # months 0..8 sit at positions L-1 .. L+7
T3[ci, h["mi"].to_numpy() + L - 1] = CH
CATN = ["offer_name", "prgname", "type_offre", "localisation"]
codes, sizes = np.zeros((len(ids), 9, len(CATN)), "int64"), []
for j, c in enumerate(CATN):
    v = h[c].astype(str); vc = v.value_counts(); keep = vc[vc >= 200].index
    cc = pd.Categorical(np.where(v.isin(keep), v, "rare"))
    codes[ci, h["mi"].to_numpy(), j] = cc.codes + 1
    sizes.append(len(cc.categories) + 1)
mobv = pd.concat([train.set_index("msisdn")["ligne_pdt"], test.set_index("msisdn")["ligne_pdt"]])
mobv = mobv[~mobv.index.duplicated()].reindex(ids).str.lower().str.startswith("mob").to_numpy()
past_rows = h[h["mi"].between(1, 7) & (h["elig"] > 0) & h["lab_next"].notna()]
PC, PA, PY = ids.get_indexer(past_rows["msisdn"]), past_rows["mi"].to_numpy(), past_rows["lab_next"].to_numpy("float32")
log(f"GRU data: {len(ids):,} customers, {CH.shape[1]} channels, {len(PC):,} past transitions (rate {PY.mean():.3f}) | {DEV}")

tr_mob = train["ligne_pdt"].str.lower().str.startswith("mob").to_numpy()
te_mob = test["ligne_pdt"].str.lower().str.startswith("mob").to_numpy()
tr_el = s1v.reindex(train["msisdn"]).fillna(0).to_numpy() > 0
te_el = s1t.reindex(test["msisdn"]).fillna(0).to_numpy() > 0
y_all = train["churn_oct"].to_numpy()
OC = ids.get_indexer(train["msisdn"]); TC = ids.get_indexer(test["msisdn"])

class Net(nn.Module):
    def __init__(s, c, d=128):
        super().__init__()
        s.inp = nn.Sequential(nn.Linear(c, d), nn.LayerNorm(d), nn.GELU(), nn.Dropout(0.1))
        s.gru = nn.GRU(d, d, 2, batch_first=True, dropout=0.15)
        s.emb = nn.ModuleList([nn.Embedding(n, 12) for n in sizes])
        s.head = nn.Sequential(nn.Linear(3 * d + 12 * len(sizes) + 1, d), nn.GELU(), nn.Dropout(0.3), nn.Linear(d, 2))
    def forward(s, x, e, m):
        z = s.inp(x); o, _ = s.gru(z)
        f = torch.cat([o[:, -1], o.mean(1), z[:, -1], *[em(e[:, j]) for j, em in enumerate(s.emb)], m[:, None].float()], 1)
        return s.head(f).gather(1, m[:, None].long())[:, 0]          # one output per product

GT, GC, GM = torch.tensor(T3, device=DEV), torch.tensor(codes, device=DEV), torch.tensor(mobv, device=DEV)
OFF = torch.arange(L, device=DEV)
NZ = len(SEQ)
class Tfm(nn.Module):
    def __init__(s, c, d=128):
        super().__init__()
        s.inp = nn.Linear(c, d); s.pos = nn.Parameter(torch.randn(1, L + 1, d) * 0.02); s.cls = nn.Parameter(torch.zeros(1, 1, d))
        s.enc = nn.TransformerEncoder(nn.TransformerEncoderLayer(d, 4, 2 * d, 0.15, "gelu", batch_first=True, norm_first=True), 3)
        s.emb = nn.ModuleList([nn.Embedding(n, 12) for n in sizes])
        s.head = nn.Sequential(nn.LayerNorm(2 * d + 12 * len(sizes) + 1), nn.Linear(2 * d + 12 * len(sizes) + 1, d), nn.GELU(), nn.Dropout(0.3), nn.Linear(d, 2))
    def forward(s, x, e, m):
        pad = torch.cat([torch.zeros(len(x), 1, dtype=torch.bool, device=x.device), x[:, :, -1] == 0], 1)
        z = s.enc(torch.cat([s.cls.expand(len(x), -1, -1), s.inp(x)], 1) + s.pos, src_key_padding_mask=pad)
        f = torch.cat([z[:, 0], z[:, -1], *[em(e[:, j]) for j, em in enumerate(s.emb)], m[:, None].float()], 1)
        return s.head(f).gather(1, m[:, None].long())[:, 0]
class RelGRU(nn.Module):
    """values, month-to-month changes and gap to the customer's own mean"""
    def __init__(s, c):
        super().__init__(); s.net = Net(c + 2 * NZ, 192)
    def forward(s, x, e, m):
        v, p = x[:, :, :NZ], x[:, :, -1:]
        prev = torch.cat([v[:, :1], v[:, :-1]], 1); pp = torch.cat([p[:, :1], p[:, :-1]], 1)
        mean = (v * p).sum(1, keepdim=True) / p.sum(1, keepdim=True).clamp(min=1)
        return s.net(torch.cat([(v - prev) * p * pp, (v - mean) * p, x], 2), e, m)
def batch(c, a):
    return GT[c[:, None], a[:, None] + OFF], GC[c, a], GM[c]         # months a-7 .. a
def predict(net, c, a=8):
    net.eval(); c = torch.tensor(c, device=DEV); out = []
    with torch.no_grad():
        for q in c.split(16384):
            out.append(net(*batch(q, torch.full_like(q, a))).float().cpu())
    return torch.cat(out).numpy()
EPOCHS, BS = (1 if SMOKE else 10), 2048
def fit(cls, c, a, y, seed, watch):
    torch.manual_seed(seed); net = cls(T3.shape[2]).to(DEV)
    c, a, y = torch.tensor(c, device=DEV), torch.tensor(a, device=DEV), torch.tensor(y, device=DEV)
    lr = 1e-3 if cls is Tfm else 2e-3
    opt = torch.optim.AdamW(net.parameters(), lr=lr, weight_decay=0.02)
    steps = EPOCHS * (len(c) // BS + 1)
    sch = torch.optim.lr_scheduler.OneCycleLR(opt, lr, total_steps=steps, pct_start=0.15)
    for ep in range(EPOCHS):
        net.train()
        for q in torch.randperm(len(c), device=DEV).split(BS):
            loss = nn.functional.binary_cross_entropy_with_logits(net(*batch(c[q], a[q])), y[q])
            opt.zero_grad(); loss.backward(); nn.utils.clip_grad_norm_(net.parameters(), 1.0); opt.step(); sch.step()
    return [predict(net, w) for w in watch]

EL = np.where(tr_el)[0]
strat = y_all[EL] * 2 + tr_mob[EL]
SEEDS = (1,) if SMOKE else tuple(int(q) for q in os.environ.get("SEEDS", "1,2,3").split(","))
TAG = os.environ.get("TAG", "")            # e.g. SEEDS=4,5,6 NETS=gru TAG=b adds a second GRU average
SC = {}
FOLDS = list(StratifiedKFold(5, shuffle=True, random_state=77).split(EL, strat))      # same customer folds as v13
for nm, cls in [q for q in (("gru", Net), ("tfm", Tfm), ("rel", RelGRU)) if q[0] in os.environ.get("NETS", "gru,tfm,rel").split(",")]:
    oo, te_ = np.zeros(len(train)), np.zeros(len(test))
    for f, (a, b) in enumerate(FOLDS):
        A, B = EL[a], EL[b]
        c = np.concatenate([PC, OC[A]]); m = np.concatenate([PA, np.full(len(A), 8)]).astype("int64")
        yy = np.concatenate([PY, y_all[A].astype("float32")])
        for sd in SEEDS:
            pb, pt = fit(cls, c, m, yy, 100 * f + sd, (OC[B], TC))
            oo[B] += pb / len(SEEDS); te_ += pt / (5 * len(SEEDS))
        log(f"NET {nm} fold {f} done")
    SC[nm] = (oo, te_)
    pd.DataFrame({"msisdn": train["msisdn"], nm: oo}).to_parquet(OUT / f"t1_{nm}{TAG}_val.parquet", index=False)
    pd.DataFrame({"msisdn": test["msisdn"], nm: te_}).to_parquet(OUT / f"t1_{nm}{TAG}_test.parquet", index=False)
    for pm in (True, False):
        q = tr_el & (tr_mob == pm)
        log(f"NET {nm} {'Mobile' if pm else 'FWA'}: out-of-fold PR-AUC {AP(y_all[q], oo[q]):.4f}")
