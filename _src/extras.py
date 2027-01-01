"""web_data.py 之後執行：data.json 加上 國安基金進出場、每輪漲回前高時間、各產業大跌買進統計（含最佳個股K線）。"""
import json, numpy as np, pandas as pd
from pathlib import Path
from bt import load
from fetch_ind import IND
ROOT = Path(__file__).resolve().parent
P = ROOT / "web/data.json"
D = json.load(open(P, encoding="utf-8"))
tx = pd.read_csv(ROOT / "data/taiex.csv", parse_dates=["date"]).set_index("date").close
tx = tx[tx.index <= D["asof"]]
LAST = tx.index[-1]
TR = pd.read_csv(ROOT / "data/taiex_tr.csv", parse_dates=["date"]).set_index("date").price
TR = TR[TR.index <= LAST]
E0 = pd.Timestamp("1990-01-01")

# 1. 國安基金
NSF = Path(r"E:\Desktop\我的專案\台股國安基金\nsf_events.json")
if not NSF.exists(): NSF = ROOT / "nsf_events.json"     # 雲端用專案內的副本
D["nsf"] = json.load(open(NSF, encoding="utf-8"))

# 2. 漲回前高：谷底之後第一天收盤 ≥ 前高
for c in D["camps"]:
    ref = c.get("refx", c["ref"]); seg = tx[tx.index > pd.Timestamp(c["trough"])]
    hit = seg[seg >= ref]
    if len(hit):
        r = hit.index[0]
        c["rec"] = r.strftime("%Y-%m-%d")
        c["recTd"] = int(((tx.index > pd.Timestamp(c["trough"])) & (tx.index <= r)).sum())
        c["recDays"] = (r - pd.Timestamp(c["trough"])).days
        c["fullDays"] = (r - pd.Timestamp(c["peak"])).days
    else:
        c["rec"] = None; c["recUp"] = round((ref / tx.iloc[-1] - 1) * 100, 1)
    c["downDays"] = (pd.Timestamp(c["trough"]) - pd.Timestamp(c["peak"])).days
    pk = pd.Timestamp(c["peak"])                      # 含息（報酬指數，2003 起）：回到前高那天的報酬指數
    if pk >= TR.index[0]:
        seg2 = TR[TR.index > pd.Timestamp(c["trough"])]; h2 = seg2[seg2 >= TR[TR.index <= pk].iloc[-1]]
        c["recTR"] = h2.index[0].strftime("%Y-%m-%d") if len(h2) else None
        c["recTRDays"] = (h2.index[0] - pd.Timestamp(c["trough"])).days if len(h2) else None

# 3. 各產業
names = pd.read_csv(ROOT / "data/info.csv", dtype=str).drop_duplicates("stock_id").set_index("stock_id").stock_name
def markers(s):
    a = load(s); o = a.open; cl = a.close; out = []
    for ci, c in enumerate(D["camps"]):
        for k, l in enumerate(D["levels"]):
            d = c["hits"].get(str(l))
            if d is None: continue
            d = pd.Timestamp(d)
            if d < a.index[0]: continue
            nxt = a.index[a.index > d]
            if not len(nxt): continue
            b = nxt[0]; pos = a.index.get_loc(b); ob = o.at[b]
            r1 = cl.iloc[pos + 250] / ob - 1 if pos + 250 < len(a) else None
            r3 = cl.iloc[pos + 750] / ob - 1 if pos + 750 < len(a) else None
            rn = cl[cl.index <= LAST].iloc[-1] / ob - 1
            out.append(dict(camp=ci, k=k + 1, lvl=l, sig=c["hits"][str(l)], t=b.strftime("%Y-%m-%d"),
                            r1=None if r1 is None else round(r1 * 100, 1), r3=None if r3 is None else round(r3 * 100, 1), rn=round(rn * 100, 1)))
    return out
def raw(s):
    d = pd.read_csv(ROOT / f"data/raw_{s}.csv", parse_dates=["date"]).set_index("date")
    d = d[(d.close > 0) & (d.open > 0) & (d.index <= LAST)][["open", "max", "min", "close", "Trading_Volume"]].astype(float)
    a = load(s).close
    q = d.open / d.close.shift()
    for day in q.index[(q < .6)]:                       # 股票分割：未還原跳很大、還原沒跳
        prev = d.close[d.index < day].iloc[-1]
        ar = a.at[day] / a[a.index < day].iloc[-1] if day in a.index else 0
        if ar > .8:
            f = round(prev / d.open.at[day]); m = d.index < day
            d.loc[m, ["open", "max", "min", "close"]] /= f; d.loc[m, "Trading_Volume"] *= f
            print("  分割調整", s, day.date(), f)
    return d
ind, mk_all = [], {}
for g, ss in IND.items():
    for s in ss:
        r = raw(s)
        if r.close.iloc[-1] < 10:
            print("排除低價股", s, r.close.iloc[-1]); continue
        mk_all[s] = markers(s)
        ind.append(dict(sym=s, name=names.get(s, s), ind=g, start=r.index[0].strftime("%Y-%m-%d"), px=round(r.close.iloc[-1], 2)))
D["ind"] = ind; D["indMk"] = mk_all

# 4. 每個產業的最佳個股（3/4/5 批任一方案最好的都放 K 線）
closed = [ci for ci, c in enumerate(D["camps"]) if c["end"] and c["peak"] >= "2003-08-01"]
def score(s, N):
    v = []
    for ci in closed:
        m = [x for x in mk_all[s] if x["camp"] == ci and x["k"] <= N]
        if m and all(x["r1"] is not None for x in m): v.append(np.mean([x["r1"] for x in m]))
    return (np.mean(v) if v else None), len(v)
best = set()
for N in (3, 4, 5):
    for g in IND:
        sc = [(score(x["sym"], N), x["sym"]) for x in ind if x["ind"] == g]
        mx = max(n for (_, n), _ in sc)
        ok = [(a, s) for (a, n), s in sc if a is not None and n >= max(3, mx * .7)]
        if ok:
            b = max(ok)[1]; best.add(b)
            if N == 5: print(f"{g:6s} 最佳 {b} {names.get(b, b)}  平均1年 {max(ok)[0]:.1f}%  輪數 {mx}")
for s in best:
    if s in D["inst"]: continue
    r = raw(s)
    t = np.diff(np.r_[0, (r.index - E0).days]).tolist()
    D["inst"][s] = dict(name=names.get(s, s), group="產業", index=False, start=r.index[0].strftime("%Y-%m-%d"), t=t,
                        o=r.open.round(2).tolist(), h=r["max"].round(2).tolist(), l=r["min"].round(2).tolist(), c=r.close.round(2).tolist(),
                        v=(r.Trading_Volume / 1000).round(0).astype(int).tolist())
    D["markers"][s] = mk_all[s]
json.dump(D, open(P, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print("data.json", round(P.stat().st_size / 1e6, 2), "MB；加入K線的產業最佳股", sorted(best))
for c in D["camps"]:
    print(c["peak"], c["depth"], "谷底", c["trough"], "漲回", c.get("rec"), c.get("recDays"), "天", "含息", c.get("recTR"), c.get("recTRDays"), c.get("recTd"), "交易日", "總", c.get("fullDays"))
