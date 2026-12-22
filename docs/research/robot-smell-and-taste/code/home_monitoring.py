"""Second check on real rooms: 8 MOX sensors in a home, 100 recordings of wine, banana or nothing (UCI 362).

  1. How many independent dimensions do 8 MOX sensors give in a home?
  2. How much of their slow wander is just temperature and humidity?
  3. Wine or banana? Train on the earlier recordings, test on the later ones: absolute resistance, change against the
     minutes just before, and - as a control that should carry no odour - the minutes just before alone.

Usage: python home_monitoring.py path/to/uci362.zip out.json
"""

import io, json, sys, warnings, zipfile
from datetime import datetime
import numpy as np
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
from sklearn.linear_model import LogisticRegression
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

warnings.filterwarnings("ignore")
z = zipfile.ZipFile(sys.argv[1])
meta = {}
for l in z.read("HT_Sensor_metadata.dat").decode().splitlines()[1:]:
    if l.strip():
        i, d, c, t0, dt = l.split()
        meta[int(i)] = (datetime.strptime(d, "%m-%d-%y"), c, float(t0), float(dt))
raw = zipfile.ZipFile(io.BytesIO(z.read("HT_Sensor_dataset.zip")))
with raw.open([n for n in raw.namelist() if n.endswith(".dat")][0]) as f:
    f.readline()
    D = np.loadtxt(f)
rid, t, X, TH = D[:, 0].astype(int), D[:, 1], np.log(np.clip(D[:, 2:10], 1e-3, None)), D[:, 10:12]
res = {}
print(
    "%d recordings, %s to %s ; %s"
    % (
        len(meta),
        min(m[0] for m in meta.values()).date(),
        max(m[0] for m in meta.values()).date(),
        {c: sum(m[1] == c for m in meta.values()) for c in ("wine", "banana", "background")},
    )
)

F, y, when, base_T = [], [], [], []
for i, (d, c, t0, dt) in sorted(meta.items(), key=lambda q: (q[1][0], q[1][2])):
    m = rid == i
    if m.sum() < 100:
        continue
    tt, x, th = t[m], X[m], TH[m]
    before = (tt > -0.35) & (tt < -0.02)
    during = (tt > 0.15 * dt) & (tt < dt)
    if before.sum() < 60 or during.sum() < 60:
        continue
    a, b = np.median(x[during], 0), np.median(x[before], 0)
    F.append(np.r_[a, b, np.median(th[during], 0), np.median(th[before], 0)])
    y.append(c)
    when.append(d)
F, y = np.array(F), np.array(y)
a, b = F[:, :8], F[:, 8:16]
d = a - b
print("usable recordings:", len(y))


def pr(M):
    lam = np.linalg.eigvalsh(np.corrcoef(M.T))[::-1]
    return lam.sum() ** 2 / (lam**2).sum()


stim = y != "background"
res["dims"] = dict(change_wine_banana=pr(d[stim]), absolute=pr(a))
print(
    "\n1. independent dimensions among 8 sensors: %.1f (absolute), %.1f (change during wine/banana)"
    % (res["dims"]["absolute"], res["dims"]["change_wine_banana"])
)
A = np.c_[np.ones(len(b)), F[:, 18:20], F[:, 18:20] ** 2]
r2 = []
for s in range(8):
    co, *_ = np.linalg.lstsq(A, b[:, s], rcond=None)
    r2.append(1 - np.var(b[:, s] - A @ co) / np.var(b[:, s]))
res["baseline"] = dict(sd=list(np.std(b, 0)), r2_TRH=r2)
print(
    "2. baseline before each recording wanders by a factor of %.2f-%.2f (1 sd); temperature+humidity explain %.0f-%.0f%% of it (median %.0f%%)"
    % (np.exp(np.std(b, 0).min()), np.exp(np.std(b, 0).max()), 100 * min(r2), 100 * max(r2), 100 * np.median(r2))
)
print("3. wine or banana: train on the first n recordings in time order, test on the rest")
MOD = {
    "SVM": lambda: make_pipeline(StandardScaler(), SVC(C=10)),
    "LDA": lambda: make_pipeline(StandardScaler(), LinearDiscriminantAnalysis(solver="lsqr", shrinkage="auto")),
    "kNN": lambda: make_pipeline(StandardScaler(), KNeighborsClassifier(3)),
    "LogReg": lambda: make_pipeline(StandardScaler(), LogisticRegression(max_iter=5000)),
}
yy = y[stim]
for frac in (0.4, 0.5, 0.6):
    n = int(len(yy) * frac)
    for lab, M in (("absolute", a[stim]), ("change vs just before", d[stim]), ("control: just before only", b[stim])):
        v = {k: float((f().fit(M[:n], yy[:n]).predict(M[n:]) == yy[n:]).mean() * 100) for k, f in MOD.items()}
        res.setdefault("split", []).append(dict(train=n, test=len(yy) - n, features=lab, acc=v))
        print(
            "   train %d, test %d | %-26s %s | mean %.0f%%"
            % (n, len(yy) - n, lab, " ".join("%s %.0f" % q for q in v.items()), np.mean(list(v.values())))
        )
print(
    "   always guessing the commonest class: %.0f%% ; with %d test recordings one standard error is about %.0f points"
    % (100 * max(np.mean(yy == c) for c in set(yy)), len(yy) // 2, 100 * (0.25 / (len(yy) // 2)) ** 0.5)
)
json.dump(res, open(sys.argv[2] if len(sys.argv) > 2 else "home_monitoring.json", "w"), indent=1)
