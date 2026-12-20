# %% s73 — test predictions with every component refitted on 100 % of the training customers. usage: s73 <oof tag> <out tag> <w_net> <w_spec> <nets,> <use_cb 0/1>
import sys, shutil, numpy as np
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__))); from common_t2 import load
O = __import__("os").environ["T2_WORK"].rstrip("/") + "/oof/"; n = lambda P: P / P.sum(1, keepdims=True); L = lambda f: n(np.load(O + f + ".npy") + 1e-7)
src, out, wn, ws, nets, cb = sys.argv[1:7]; wn, ws = float(wn), float(ws); classes = load(())[2]; top = [list(classes).index(c) for c in ("RET632", "RET634", "RET633", "RES761")]
lgb = .5 * L("C1sbx_full") + .5 * np.mean([L(t + "_full") for t in ("v6_a", "v6_a_b", "v6_a_p3", "v6_a_lean", "v6_a_dg", "C1")], 0)
if int(cb):
    T9 = ("RET632", "RET634", "RET633", "RES761", "REC543", "REC541", "REC5101", "RET635", "RET663"); gl = np.array([c if c in T9 else c[:3] + "_o" for c in classes]); G = sorted(set(gl)); zi = np.array([G.index(g) for g in gl]); M = np.eye(len(G))[zi]
    lgb = (lgb + n(lgb / (lgb @ M)[:, zi] * np.load(O + "cbg_groupfull.npy")[:, zi])) / 2
net = np.mean([L(t + "_full") for t in nets.split(",")], 0); P = n(np.exp((1 - wn) * np.log(lgb) + wn * np.log(net)))
s = P[:, top].sum(1, keepdims=True); P[:, top] = s * n(np.exp((1 - ws) * np.log(P[:, top] / s) + ws * np.log(L("spec_full")))); old = L(src + "_pred")
print("argmax agreement with fold-average version", round(float((P.argmax(1) == old.argmax(1)).mean()), 3), "| mean top prob", round(float(P.max(1).mean()), 3), "vs", round(float(old.max(1).mean()), 3)); np.save(O + out + "_pred.npy", P); shutil.copy(O + src + "_oof.npy", O + out + "_oof.npy")
