# %% s74 — merge extra-seed full refits with the v7 ones (weighted by seed count) and measure the seed spread
import numpy as np, shutil
O = __import__("os").environ["T2_WORK"].rstrip("/") + "/oof/"
for old, new, a, b, out in [("tf_sib", "tf_sib_s2", 3, 3, "tfx"), ("gru_sib", "gru_sib_s2", 5, 4, "grux"), ("gru_net", "gru_net_s2", 4, 3, "netx"), ("C1sb", "C1sb_s2", 3, 3, "C1sbx")]:
    try: P, Q = np.load(O + old + "_full.npy"), np.load(O + new + "_full.npy")
    except FileNotFoundError: print(out, "extra seeds missing, keeping v7 version"); shutil.copy(O + old + "_full.npy", O + out + "_full.npy"); continue
    P, Q = P / P.sum(1, keepdims=True), Q / Q.sum(1, keepdims=True)
    print(f"{out}: spread between two independent seed groups | top-class disagreement {(P.argmax(1) != Q.argmax(1)).mean():.3f} | mean |dp| {np.abs(P - Q).sum(1).mean() / 2:.4f} | mean top prob {P.max(1).mean():.3f}")
    np.save(O + out + "_full.npy", (a * P + b * Q) / (a + b))
