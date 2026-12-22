"""Six questions put to 36 months of real metal-oxide (MOX) sensor drift.

Data: UCI Machine Learning Repository, dataset 270 "Gas Sensor Array Drift at Different Concentrations"
(16 sensors, 6 gases, 10 batches over 36 months). Not redistributed here; pass the downloaded zip.

  1. How many independent dimensions do 16 MOX sensors really give?
  2. If the baseline R0 is cancelled, does a classifier trained in months 1-2 still work later?
  3. If a reference gas is measured each time and the gain error it shows is divided out,
     does the concentration read-out recover - and does it matter which gas is the reference?
  4. How fresh must that reference be? (measured now, or stored as numbers from an earlier campaign)
  5. Does every unit need its own factory calibration? One of four look-alike arrays is calibrated, the others borrow its curves.
  6. "Same as the approved sample, or different?" - no model, no training: only the distance to 3 reference sniffs, fresh or stored.

Only the baseline-normalised steady-state feature of each sensor is used (feature 2 of 8), so R0 is already cancelled.
Usage: python mox_drift.py path/to/uci270.zip out.json
"""

import json, sys, warnings, zipfile
import numpy as np
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

warnings.filterwarnings("ignore")
GAS = {1: "ethanol", 2: "ethylene", 3: "ammonia", 4: "acetaldehyde", 5: "acetone", 6: "toluene"}
MONTH = {1: "1-2", 2: "3-10", 3: "11-13", 4: "14-15", 5: "16", 6: "17-20", 7: "21", 8: "22-23", 9: "24, 30", 10: "36"}
Z = zipfile.ZipFile(sys.argv[1])


def load(b):
    y, c, X = [], [], []
    for l in Z.read(f"batch{b}.dat").decode("ascii").splitlines():
        if l.strip():
            h, *f = l.split()
            g, cc = h.split(";")
            y.append(int(g))
            c.append(float(cc))
            X.append([float(s.split(":")[1]) for s in f])
    return np.array(y), np.array(c), np.array(X).reshape(len(y), 16, 8)[:, :, 1]


B = {b: load(b) for b in range(1, 11)}
res = {}

print(
    "1. effective number of independent dimensions among 16 sensors (participation ratio) / components for 95% of variance"
)
for b in B:
    X = np.log(np.clip(B[b][2], 1.02, None))
    lam = np.linalg.eigvalsh(np.corrcoef(X.T))[::-1]
    pr, k95 = lam.sum() ** 2 / (lam**2).sum(), int(np.searchsorted(np.cumsum(lam) / lam.sum(), 0.95) + 1)
    res.setdefault("dims", []).append(dict(batch=b, months=MONTH[b], pr=pr, k95=k95))
    print("   months %-7s %.1f / %d" % (MONTH[b], pr, k95))

print("\n2. accuracy (%) of a classifier trained on months 1-2 only; six gases")
skf = StratifiedKFold(5, shuffle=True, random_state=0)
MODELS = {
    "SVM": make_pipeline(StandardScaler(), SVC(C=100)),
    "LDA": make_pipeline(StandardScaler(), LinearDiscriminantAnalysis(solver="lsqr", shrinkage="auto")),
    "kNN": make_pipeline(StandardScaler(), KNeighborsClassifier(3)),
    "LogReg": make_pipeline(StandardScaler(), LogisticRegression(max_iter=5000, alpha=0.1)),
}
acc = {}
for n, m in MODELS.items():
    cv = cross_val_score(m, B[1][2], B[1][0], cv=skf).mean() * 100
    m.fit(B[1][2], B[1][0])
    acc[n] = [cv] + [(m.predict(B[b][2]) == B[b][0]).mean() * 100 for b in range(2, 11)]
    print("   %-7s" % n, " ".join("%5.1f" % v for v in acc[n]))
print("   months ", " ".join("%5s" % MONTH[b][:5] for b in B))
res["accuracy"] = dict(months=[MONTH[b] for b in B], **acc)
rec = []
for k in (2, 5, 10):  # recalibration with k labelled sniffs per gas from the later batch
    row = []
    for b in range(2, 11):
        y, _, X = B[b]
        a = []
        for rep in range(10):
            rng = np.random.default_rng(rep)
            tr = np.concatenate([rng.permutation(np.where(y == g)[0])[:k] for g in np.unique(y)])
            te = np.setdiff1d(np.arange(len(y)), tr)
            w = np.r_[np.ones(len(B[1][0])), np.full(len(tr), 20.0)]
            m = make_pipeline(StandardScaler(), SVC(C=100)).fit(
                np.vstack([B[1][2], X[tr]]), np.r_[B[1][0], y[tr]], svc__sample_weight=w
            )
            a.append((m.predict(X[te]) == y[te]).mean() * 100)
        row.append(np.mean(a))
    rec.append(dict(k=k, acc=row))
    print(
        "   recalibrated with %2d sniffs per gas:" % k, " ".join("%5.1f" % v for v in row), "| mean %.1f" % np.mean(row)
    )
res["recalibration"] = rec

print(
    "\n3. concentration read-out: typical factor by which it is off (1.00 = exact), months 3-36, model from months 1-2"
)
L = {b: np.log(np.clip(B[b][2], 1.02, None)) for b in B}
y1, c1, X1 = B[1][0], B[1][1], L[1]
A, N, SD, RG = np.zeros((7, 16)), np.zeros((7, 16)), np.zeros((7, 16)), {}
for g in GAS:
    m = y1 == g
    lc = np.log(c1[m])
    RG[g] = (c1[m].min() * 0.95, c1[m].max() * 1.05)
    for s in range(16):
        N[g, s], A[g, s] = np.polyfit(lc, X1[m, s], 1)
        SD[g, s] = np.std(X1[m, s] - A[g, s] - N[g, s] * lc) + 0.03


def pick(b, g):
    y, c = B[b][0], B[b][1]
    return np.where((y == g) & (c >= RG[g][0]) & (c <= RG[g][1]))[0]


def factor(target, ref, k, reps=40):
    """median over batches of exp(median |ln(read/true)|); ref: gas whose k sniffs give the per-sensor gain error"""
    per = []
    for b in range(2, 11):
        use = pick(b, target)
        if len(use) < 8:
            continue
        e = []
        for rep in range(reps if ref else 1):
            rng = np.random.default_rng(1000 * b + 10 * target + rep)
            u, d = use, 0.0
            if ref:
                i = pick(b, ref)
                if len(i) < k:
                    break
                i = rng.permutation(i)[:k]
                d = np.median(L[b][i] - (A[ref] + N[ref] * np.log(B[b][1][i])[:, None]), 0)
                u = np.setdiff1d(use, i)
                if len(u) < 3:
                    break
            w = N[target] ** 2 / SD[target] ** 2
            est = ((L[b][u] - d - A[target]) / N[target] * w).sum(1) / w.sum()
            e.append(np.median(np.abs(est - np.log(B[b][1][u]))))
        if e:
            per.append(np.mean(e))
    return float(np.exp(np.median(per)))


better = total = 0
tab = []
for t in GAS:
    none = factor(t, 0, 0)
    same = {k: factor(t, t, k) for k in (1, 3, 5)}
    oth = {GAS[r]: factor(t, r, 3) for r in GAS if r != t}
    better += sum(v < none for v in oth.values())
    total += len(oth)
    tab.append(dict(target=GAS[t], none=none, same=same, others=oth))
    print(
        "   %-13s no reference %.2f | same gas, 1/3/5 sniffs %.2f %.2f %.2f | another gas %s"
        % (
            GAS[t],
            none,
            same[1],
            same[3],
            same[5],
            " ".join("%s %.2f" % (a[:7], v) for a, v in sorted(oth.items(), key=lambda q: q[1])),
        )
    )
print("   another gas as reference beats no reference in %d of %d pairs" % (better, total))
res["reference"] = dict(table=tab, better=better, total=total)

print("\n4. the same reference gas, measured in the same campaign or taken from an earlier one (3 sniffs)")
print("   'none': the same gas-campaign pairs read without any reference")
MID = {1: 1.5, 2: 6.5, 3: 12, 4: 14.5, 5: 16, 6: 18.5, 7: 21, 8: 22.5, 9: 27, 10: 36}  # middle of each campaign, months


def read_off(b, src, g, cols, a, n, sd, reps=30):
    """median |ln(read/true)| for gas g in campaign b; src: campaign that supplied the 3 reference sniffs (None: no reference)"""
    use = pick(b, g)
    w = n**2 / sd**2
    X = L[b][:, cols]
    if len(use) < 8:
        return None
    est = lambda u, d: ((X[u] - d - a) / n * w).sum(1) / w.sum()
    if src is None:
        return float(np.median(np.abs(est(use, 0.0) - np.log(B[b][1][use]))))
    i0 = pick(src, g)
    e = []
    if len(i0) < 3:
        return None
    for rep in range(reps):
        i = np.random.default_rng(1000 * b + 10 * g + rep).permutation(i0)[:3]
        d = np.median(L[src][i][:, cols] - (a + n * np.log(B[src][1][i])[:, None]), 0)
        u = np.setdiff1d(use, i) if src == b else use
        e.append(np.median(np.abs(est(u, d) - np.log(B[b][1][u]))))
    return float(np.mean(e))


ALL = list(range(16))
rows = [
    (MID[b] - MID[s], read_off(b, s, g, ALL, A[g], N[g], SD[g]), read_off(b, None, g, ALL, A[g], N[g], SD[g]))
    for g in GAS
    for b in range(2, 11)
    for s in range(1, b + 1)
]
rows = np.array([r for r in rows if r[1] is not None])
res["reference_age"] = []
for lab, lo, hi in (
    ("same campaign", -1, 0.1),
    ("1-3 months old", 0.1, 3),
    ("3-8 months old", 3, 8),
    ("8-15 months old", 8, 15),
    ("15-35 months old", 15, 40),
    ("all older ones", 0.1, 40),
):
    v, none = np.exp(rows[(rows[:, 0] > lo) & (rows[:, 0] <= hi), 1:].astype(float)).T
    q = [float(x) for x in np.percentile(v, [25, 50, 75])]
    r = dict(label=lab, n=len(v), q25=q[0], median=q[1], q75=q[2])
    r.update(none=float(np.median(none)), better_than_none=float(np.mean(v < none)))
    res["reference_age"].append(r)
    print(
        "   %-18s off by x%.2f (middle half %.2f-%.2f), none x%.2f, better than none in %.0f%% of %d gas-campaign pairs"
        % (lab, q[1], q[0], q[2], r["none"], 100 * r["better_than_none"], len(v))
    )

print("\n5. four look-alike arrays of 4 sensors (one unit of each type); only one is calibrated, in months 1-2")
DEV = [[0, 2, 4, 6], [1, 3, 5, 7], [8, 10, 12, 14], [9, 11, 13, 15]]
rows = []
for a_, cal in enumerate(DEV):
    for e_, dev in enumerate(DEV):
        for g in GAS:
            for b in range(2, 11):
                no, ref = (
                    read_off(b, None, g, dev, A[g, cal], N[g, cal], SD[g, cal]),
                    read_off(b, b, g, dev, A[g, cal], N[g, cal], SD[g, cal]),
                )
                if no is not None and ref is not None:
                    rows.append((a_ == e_, no, ref))
rows = np.array(rows, float)
res["units"] = {}
for lab, same in (("the calibrated array itself", 1), ("arrays that were never calibrated", 0)):
    m = rows[:, 0] == same
    v = [float(np.exp(np.median(rows[m, k]))) for k in (1, 2)]
    q = [float(x) for x in np.exp(np.percentile(rows[m, 2], [25, 75]))]
    res["units"][lab] = dict(no_reference=v[0], same_gas=v[1], q25=q[0], q75=q[1], n=int(m.sum()))
    print("   %-34s no reference x%.2f | 3 same-gas sniffs x%.2f   (months 3-36)" % (lab, *v))

print(
    "\n6. same or different? distance to 3 reference sniffs of the approved gas at the approved concentration, no model at all"
)


def auc(p, n):
    n = np.sort(n)
    return float((np.searchsorted(n, p) + np.searchsorted(n, p, side="right")).mean() / 2 / len(n))


res["same_or_different"] = {}
for lab, cols in (("16 sensors", ALL), ("4 sensors", DEV[0])):
    for name, src in (
        ("fresh, same campaign", lambda b: b),
        ("stored, campaign before", lambda b: b - 1),
        ("stored, months 1-2", lambda b: 1),
    ):
        same, gas, dbl = [], [], []
        for b in range(2, 11):
            yb, cb = B[b][0], B[b][1]
            for g in GAS:
                for q in np.unique(cb[yb == g]):
                    here = np.where((yb == g) & (cb == q))[0]
                    at = lambda k: np.where((B[k][0] == g) & (B[k][1] == q))[0]
                    if len(here) < 5 or min(len(at(1)), len(at(b - 1))) < 3:
                        continue  # the same cells for all three references
                    s_ = src(b)
                    other = np.where(yb != g)[0]
                    r2 = cb / q
                    two = np.where((yb == g) & (((r2 >= 1.8) & (r2 <= 2.2)) | ((r2 >= 0.45) & (r2 <= 0.56))))[0]
                    for rep in range(5):
                        i = np.random.default_rng(100 * b + rep).permutation(at(s_))[:3]
                        ref = L[s_][i][:, cols].mean(0)
                        w = np.random.default_rng(rep)
                        dist = lambda k: list(np.sqrt(np.mean((L[b][k][:, cols] - ref) ** 2, 1)))
                        same += dist(w.permutation(np.setdiff1d(here, i) if s_ == b else here)[:5])
                        gas += dist(w.permutation(other)[:5])
                        dbl += dist(w.permutation(two)[:5])
        t = np.percentile(same, 90)
        v = dict(
            auc_gas=auc(gas, same),
            auc_x2=auc(dbl, same),
            gas=float(np.mean(np.array(gas) > t)),
            x2=float(np.mean(np.array(dbl) > t)),
            n=len(same),
        )
        res["same_or_different"][lab + ", " + name] = v
        print(
            "   %-10s %-24s with 10 %% false alarms it flags %2.0f%% of other gases and %2.0f%% of twice/half the amount   (area under curve %.2f / %.2f)"
            % (lab, name, 100 * v["gas"], 100 * v["x2"], v["auc_gas"], v["auc_x2"])
        )
json.dump(res, open(sys.argv[2] if len(sys.argv) > 2 else "mox_drift.json", "w"), indent=1)
