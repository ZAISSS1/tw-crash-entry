"""美國 S&P 500：同一套大跌規則（250 日高點、跌 10% 起算、創新高結束、−10～−30% 五批）→ data.json 的 spx"""
import json, numpy as np, pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parent
P = ROOT / "web/data.json"
D = json.load(open(P, encoding="utf-8"))
LV = [-10, -15, -20, -25, -30]
s = pd.read_csv(ROOT / "data/spx.csv", parse_dates=["date"]).set_index("date").sort_index()
s = s[(s.Close > 0)]
s.loc[s.Open <= 0, "Open"] = s.Close.shift(1)
C, O = s.Close, s.Open
L = s.Low.where((s.Low > 0) & (s.Low <= s.Close), s.Close)   # 盤中最低：碰到就算
HI = C.rolling(250, min_periods=1).max()
camps, cur = [], None
for d in C.index:
    t, h, tl = C.at[d], HI.at[d], L.at[d]
    if cur is None and tl <= h * .9:
        cur = dict(ref=h, start=d, end=None, hits={}, peak=C[:d][C[:d] == h].index[-1]); camps.append(cur)
    elif cur is not None and t >= h:
        cur["end"] = d; cur = None
    if cur is not None:
        for l in LV:
            if l not in cur["hits"] and tl / cur["ref"] - 1 <= l / 100: cur["hits"][l] = d
F = lambda x: x.strftime("%Y-%m-%d")
out, mk = [], []
for ci, c in enumerate(camps):
    seg = L[c["peak"]:(c["end"] or C.index[-1])]
    out.append(dict(peak=F(c["peak"]), ref=round(float(c["ref"]), 2), start=F(c["start"]), end=F(c["end"]) if c["end"] is not None else None,
                    trough=F(seg.idxmin()), low=round(float(seg.min()), 2), depth=round((seg.min() / c["ref"] - 1) * 100, 1),
                    hits={str(k): F(v) for k, v in c["hits"].items()}))
    for k, l in enumerate(LV):
        d = c["hits"].get(l)
        if d is None: continue
        nx = C.index[C.index > d]
        if not len(nx): continue
        b = nx[0]; pos = C.index.get_loc(b); ob = O.at[b]
        r1 = C.iloc[pos + 250] / ob - 1 if pos + 250 < len(C) else None
        mk.append(dict(camp=ci, k=k + 1, lvl=l, sig=F(d), t=F(b), px=round(float(ob), 2), r1=None if r1 is None else round(r1 * 100, 1)))
closed = [c for c in out if c["end"]]
prob = {str(l): round(sum(str(l) in c["hits"] for c in closed) / len(closed) * 100) for l in LV}
lvl = {}
for l in LV:
    r = [m["r1"] for m in mk if m["lvl"] == l and m["r1"] is not None]
    lvl[str(l)] = dict(n=len(r), med=round(float(np.median(r)), 1) if r else None, win=round(np.mean([x > 0 for x in r]) * 100) if r else None,
                       worst=min(r) if r else None)
E0 = pd.Timestamp("1990-01-01")
dt = np.diff(np.r_[0, (C.index - E0).days]).tolist()
D["spx"] = dict(name="S&P 500", start=F(C.index[0]), lastD=F(C.index[-1]), t=dt, o=O.round(2).tolist(), h=s.High.round(2).tolist(),
                l=s.Low.round(2).tolist(), c=C.round(2).tolist(), v=(s.Volume / 1e8).round(0).astype(int).tolist(),
                camps=out, markers=mk, prob=prob, lvl=lvl, nClosed=len(closed))
P.write_text(json.dumps(D, ensure_ascii=False, separators=(",", ":"), default=lambda o: o.item()), encoding="utf-8")
print("S&P 500", F(C.index[0]), "→", F(C.index[-1]), "大跌", len(out), "輪（已結束", len(closed), "）機率", prob)
for c in out[-6:]: print(c["peak"], c["depth"], c["end"], list(c["hits"]))
print(lvl)
