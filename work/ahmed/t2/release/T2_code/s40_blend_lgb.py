# %% s40 — LightGBM part of the blend, fold version: half C1sb, half the mean of the six other models
import os, numpy as np
O = os.environ["T2_WORK"].rstrip("/") + "/oof/"; T = ["v6_a", "v6_a_b", "v6_a_p3", "v6_a_lean", "v6_a_dg", "C1"]
for k in ("oof", "pred"): np.save(O + f"bl_lgb1_{k}.npy", np.load(O + f"C1sb_{k}.npy") * .5 + sum(np.load(O + f"{t}_{k}.npy") for t in T) / len(T) * .5)
print("bl_lgb1 written")
