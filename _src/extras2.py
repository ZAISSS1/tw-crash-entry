"""extras.py 之後執行：data.json 加上
1. dca：等大跌分批 vs 定期定額 vs 一次全買（一筆 100 萬、每月存 1 萬 兩種情境）
2. indEx：各產業「事前可選」＝大跌開始前 60 個交易日成交金額最大的那檔（買的當下就知道）
3. 每個進場點買進後 1 年內最大再跌幅（markers / indMk 的 dd 欄）、加權指數每批觸發後再跌到谷底幅度（camps 的 mae）"""
import json, numpy as np, pandas as pd
from pathlib import Path
from bt import load, BUY_FEE
from fetch_ind import IND
ROOT = Path(__file__).resolve().parent
P = ROOT / "web/data.json"
D = json.load(open(P, encoding="utf-8"))
LAST = pd.Timestamp(D["asof"])
LV = D["levels"]
CASH_R = 0.01 / 250
tx = pd.read_csv(ROOT / "data/taiex.csv", parse_dates=["date"]).set_index("date").close
tx = tx[tx.index <= LAST]

# ---------- 3. 買進後再跌 ----------
for c in D["camps"]:
    c["mae"] = {l: round(min(0, (c["low"] / (c["refx"] * (1 + int(l) / 100)) - 1) * 100), 1) for l, d in c["hits"].items()}   # 從觸發價算
_px = {}
def px(s):
    if s not in _px:
        a = load(s); _px[s] = a[a.index <= LAST]
    return _px[s]
def add_dd(s, ms):
    a = px(s)
    for m in ms:
        b = pd.Timestamp(m["t"])
        if b not in a.index: m["dd"] = None; continue
        pos = a.index.get_loc(b); seg = a.close.iloc[pos:pos + 251]
        m["dd"] = round(min(0.0, seg.min() / a.open.at[b] - 1) * 100, 1)
        m["dd1"] = pos + 250 < len(a)                      # 是否滿 1 年
for s, ms in D["markers"].items(): add_dd(s, ms)
for s, ms in D["indMk"].items(): add_dd(s, ms)

# ---------- 1. 定期定額比較 ----------
# 訊號：每一輪每一階的觸發日（收盤），隔天開盤買
SIG = []
for c in D["camps"]:
    for l, d in c["hits"].items():
        SIG.append((pd.Timestamp(d), LV.index(int(l))))
def sim(s, start, mode, N=5, monthly=None, lump=1e6):
    """mode: 'crash'（等大跌分批）, 'lump'（第一天全買）, 'dca12'（一筆錢分 12 個月）, 'dca'（每月存錢立刻買）"""
    a = px(s); a = a[a.index >= start]
    dates = a.index; O = a.open.values; C = a.close.values
    first_of_month = np.r_[True, dates.month[1:] != dates.month[:-1]]
    buy_at = {}                                          # 交易日 → 要買的 (階 k) 清單
    for d, k in SIG:
        if k >= N or d < dates[0] - pd.Timedelta(days=0): continue
        nxt = dates[dates > d]
        if len(nxt) and d >= dates[0]: buy_at.setdefault(nxt[0], []).append(k)
    cash = 0.0 if monthly else float(lump); sh = 0.0; contrib = 0.0 if monthly else float(lump)
    flows, vals, stock_ratio = [], [], []
    if not monthly: flows.append((dates[0], -lump))
    mi = 0
    for i, d in enumerate(dates):
        if i: cash *= 1 + CASH_R
        if monthly and first_of_month[i]:
            cash += monthly; contrib += monthly; flows.append((d, -monthly))
        spend = 0.0
        if mode == "lump" and i == 0: spend = cash
        elif mode == "dca" and first_of_month[i]: spend = cash
        elif mode == "dca12" and first_of_month[i] and mi < 12:
            spend = min(cash, lump / 12); mi += 1
        elif mode == "crash" and d in buy_at:
            for k in sorted(buy_at[d]):
                if monthly: amt = cash / (N - k)              # 存起來的錢：第 k 階用掉剩下的 1/(N−k)，最後一階全部買完
                else: amt = min(cash, lump / N)               # 一筆錢：每階固定 1/N
                cash -= amt; sh += amt * (1 - BUY_FEE) / O[i]
        if spend:
            cash -= spend; sh += spend * (1 - BUY_FEE) / O[i]
        v = cash + sh * C[i]; vals.append(v); stock_ratio.append(sh * C[i] / v if v else 0)
    V = pd.Series(vals, index=dates)
    flows.append((dates[-1], V.iloc[-1]))
    yrs = (dates[-1] - dates[0]).days / 365.25
    out = dict(end=round(V.iloc[-1] / 1e4, 1), contrib=round(contrib / 1e4, 1), mult=round(V.iloc[-1] / contrib, 2),
               irr=round(xirr(flows) * 100, 2), cashAvg=round((1 - np.mean(stock_ratio)) * 100, 0), cashEnd=round(cash / V.iloc[-1] * 100, 0))
    if not monthly:
        out["cagr"] = round(((V.iloc[-1] / lump) ** (1 / yrs) - 1) * 100, 2)
        out["mdd"] = round(((V / V.cummax()) - 1).min() * 100, 1)
    return out
def xirr(flows):
    t0 = flows[0][0]; ts = np.array([(d - t0).days / 365.25 for d, _ in flows]); cf = np.array([v for _, v in flows])
    lo, hi = -0.99, 1.0
    f = lambda r: (cf / (1 + r) ** ts).sum()
    for _ in range(200):
        mid = (lo + hi) / 2
        if f(mid) > 0: lo = mid
        else: hi = mid
    return mid
DCA_SYMS = ["0050", "006208", "0056", "00878", "2330", "2412", "2881", "金融8檔等權", "電信3檔等權", "00631L"]
PERIODS = {"c2003": "2003-08-04", "c2008": "2008-03-03", "c2014": "2014-11-03", "c2017": "2017-10-02", "c2020": "2020-08-03"}
dca = dict(syms=[], periods=PERIODS, lump={}, mon={})
for s in DCA_SYMS:
    if s not in D["inst"] and not s.endswith("等權"): continue
    a = px(s); dca["syms"].append(s)
    for tag, st in PERIODS.items():
        if a.index[0] > pd.Timestamp(st) + pd.Timedelta(days=10): continue
        L = {"lump": sim(s, st, "lump"), "dca12": sim(s, st, "dca12")}
        M = {"dca": sim(s, st, "dca", monthly=1e4)}
        for N in (3, 4, 5):
            L[f"c{N}"] = sim(s, st, "crash", N=N); M[f"c{N}"] = sim(s, st, "crash", N=N, monthly=1e4)
        dca["lump"][f"{s}|{tag}"] = L; dca["mon"][f"{s}|{tag}"] = M
D["dca"] = dca
for tag in ("c2003", "c2017"):
    L = dca["lump"][f"0050|{tag}"]; M = dca["mon"][f"0050|{tag}"]
    print("0050", tag, "一筆：", {k: v["cagr"] for k, v in L.items()}, "每月：", {k: (v["irr"], v["end"]) for k, v in M.items()})

# ---------- 2. 產業事前可選 ----------
money = {}
def avg_money(s, start):
    if s not in money:
        r = pd.read_csv(ROOT / f"data/raw_{s}.csv", parse_dates=["date"]).set_index("date")
        money[s] = r.Trading_money.astype(float)
    m = money[s][money[s].index < start].tail(60)
    return m.mean() if len(m) >= 40 else None
closed = [ci for ci, c in enumerate(D["camps"]) if c["end"] and c["peak"] >= "2003-08-01"]
indsyms = {}
for x in D["ind"]: indsyms.setdefault(x["ind"], []).append(x["sym"])
indEx = {}
for N in (3, 4, 5):
    R = {}
    for g, ss in indsyms.items():
        vals, picks = [], []
        for ci in closed:
            st = pd.Timestamp(D["camps"][ci]["start"])
            cand = [(avg_money(s, st), s) for s in ss]
            cand = [(m, s) for m, s in cand if m is not None]
            if not cand: continue
            s = max(cand)[1]
            ms = [x for x in D["indMk"][s] if x["camp"] == ci and x["k"] <= N]
            if not ms or any(x["r1"] is None for x in ms): continue
            v = float(np.mean([x["r1"] for x in ms])); vals.append(v); picks.append([ci, s, round(v, 1)])
        if vals:
            R[g] = dict(a=round(float(np.mean(vals)), 1), n=len(vals), win=round(sum(v > 0 for v in vals) / len(vals) * 100), worst=round(min(vals), 1), picks=picks)
    indEx[N] = R
D["indEx"] = indEx
for g, r in indEx[5].items():
    print(f"{g:6s} 事前 {r['a']:6.1f}%  {r['n']} 輪  常選", pd.Series([p[1] for p in r["picks"]]).value_counts().head(2).to_dict())
json.dump(D, open(P, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print("data.json", round(P.stat().st_size / 1e6, 2), "MB")
