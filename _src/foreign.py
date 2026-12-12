"""margin.py 之後執行：外資（含外資自營）全市場買賣超
1. 每輪大跌：前高→谷底外資累計賣超（億元、幾天的成交額）、最大單日賣超、外資 20 日累計翻正（回補）的日子
2. 回測（事先固定的訊號，大跌期間第一次出現，隔天開盤買 0050）：
   A 累計賣超達 2／3／4 天成交額（成交額＝前高前 60 天平均，因為市場規模每年不同）
   B 外資 10 日／20 日累計賣超翻正（指數已跌 15% 以上後）
   C 單日賣超 ≥ 當天成交額 20%（投降式賣壓）
   D 組合：指數 −20% ＋ 累計賣超 3 天成交額
   法人買賣超下午 3 點公布，隔天開盤買沒有偷看。"""
import json, numpy as np, pandas as pd
from pathlib import Path
from bt import load
ROOT = Path(__file__).resolve().parent
P = ROOT / "web/data.json"
D = json.load(open(P, encoding="utf-8"))
LAST = pd.Timestamp(D["asof"])
t = pd.read_csv(ROOT / "data/taiex.csv", parse_dates=["date"]).set_index("date")
t = t[t.index <= LAST]; tx = t.close; mon = (t.Trading_money / 1e8).where(t.Trading_money > 0)
d = pd.read_csv(ROOT / "data/inst_total.csv", parse_dates=["date"])
f = d[d.name.isin(["Foreign_Investor", "Foreign_Dealer_Self"])].groupby("date")[["buy", "sell"]].sum()
net = ((f.buy - f.sell) / 1e8).reindex(tx.index).dropna()
pctd = (net / mon.reindex(net.index) * 100)
s10, s20 = net.rolling(10).sum(), net.rolling(20).sum()
a50 = load("0050"); a50 = a50[a50.index <= LAST]
def ret(b, n):
    if b is None or b not in a50.index: return None
    p = a50.index.get_loc(b)
    return round((a50.close.iloc[p + n] / a50.open.iloc[p] - 1) * 100, 1) if p + n < len(a50) else None

camps, SIG = [], {k: [] for k in ["A2", "A3", "A4", "B10", "B20", "C20", "D"]}
for ci, c in enumerate(D["camps"]):
    pk, trd = pd.Timestamp(c["peak"]), pd.Timestamp(c["trough"])
    if pk < net.index[0] + pd.Timedelta(days=30): continue
    end = pd.Timestamp(c["end"]) if c["end"] else LAST
    base = mon[:pk].tail(60).mean()
    cum = net[(net.index > pk) & (net.index <= end)].cumsum()
    cumT = cum[:trd].iloc[-1] if len(cum[:trd]) else 0.0
    seg = net[(net.index > pk) & (net.index <= end)]
    up20 = s20[(s20.index > trd) & (s20.index <= end)]; up20 = up20[(up20 > 0) & (up20.shift() <= 0)]
    worst = pctd[(pctd.index > pk) & (pctd.index <= end)]
    camps.append(dict(camp=ci, peak=c["peak"], base=round(base), cum=round(cumT), days=round(cumT / base, 2), closed=bool(c["end"]),
                      cumMin=round(cum.min()), cumMinD=cum.idxmin().strftime("%Y-%m-%d") if len(cum) else None,
                      worstD=worst.idxmin().strftime("%Y-%m-%d") if len(worst) else None, worst=round(float(worst.min()), 1) if len(worst) else None,
                      worstAmt=round(float(net[worst.idxmin()])) if len(worst) else None,
                      turn=up20.index[0].strftime("%Y-%m-%d") if len(up20) else None, turnLag=int((up20.index[0] - trd).days) if len(up20) else None))
    st = pd.Timestamp(c["start"])
    days = tx[(tx.index >= st) & (tx.index <= end)].index
    dd = tx[days] / c["refx"] - 1
    def first(cond):
        for x in days:
            if x in net.index and cond(x): return x
    hits = {
        "A2": first(lambda x: cum.get(x, 0) <= -2 * base), "A3": first(lambda x: cum.get(x, 0) <= -3 * base), "A4": first(lambda x: cum.get(x, 0) <= -4 * base),
        "B10": first(lambda x: dd[x] <= -.15 and s10[x] > 0 and s10.shift().get(x, 1) <= 0 and (dd[:x] <= -.15).sum() > 1),
        "B20": first(lambda x: dd[x] <= -.15 and s20[x] > 0 and s20.shift().get(x, 1) <= 0 and (dd[:x] <= -.15).sum() > 1),
        "C20": first(lambda x: pctd.get(x, 0) <= -20),
        "D": first(lambda x: dd[x] <= -.20 and cum.get(x, 0) <= -3 * base)}
    for k, x in hits.items():
        if x is None: continue
        nxt = tx.index[tx.index > x]; b = nxt[0] if len(nxt) else None
        after = tx[(tx.index >= x) & (tx.index <= end)]
        SIG[k].append(dict(camp=ci, d=x.strftime("%Y-%m-%d"), tx=round(tx[x]), dd=round(dd[x] * 100, 1), net=round(float(net[x])),
                           cumD=round(float(cum.get(x, 0)) / base, 2), more=round((after.min() / tx[x] - 1) * 100, 1),
                           toTr=int((trd - x).days), closed=bool(c["end"]), r60=ret(b, 60), r250=ret(b, 250)))
closedN = sum(r["closed"] for r in camps)
def summ(L):
    L2 = [x for x in L if x["closed"]]
    if not L2: return dict(n=0, N=closedN)
    md = lambda k: float(np.median([x[k] for x in L2 if x[k] is not None])) if [x for x in L2 if x[k] is not None] else None
    r1 = [x["r250"] for x in L2 if x["r250"] is not None]
    return dict(n=len(L2), N=closedN, more=md("more"), worst=min(x["more"] for x in L2), toTr=md("toTr"), near=sum(x["more"] > -5 for x in L2),
                r60=md("r60"), r250=round(float(np.mean(r1)), 1) if r1 else None, win=round(sum(v > 0 for v in r1) / len(r1) * 100) if r1 else None)
NAME = {"A2": "外資累計賣超達 2 天成交額", "A3": "外資累計賣超達 3 天成交額", "A4": "外資累計賣超達 4 天成交額",
        "B10": "外資 10 日累計翻成買超（指數已跌 15%）", "B20": "外資 20 日累計翻成買超（指數已跌 15%）",
        "C20": "單日賣超 ≥ 成交額 20%", "D": "★指數 −20% ＋ 外資累計賣超 3 天成交額"}
bt = {k: dict(summ(v), name=NAME[k], sig=v) for k, v in SIG.items()}
# 同一批輪次的指數跌幅對照
ref = {}
cset = {r["camp"] for r in camps}
for l in D["levels"]:
    L = []
    for ci in cset:
        c = D["camps"][ci]; x = c["hits"].get(str(l))
        if not x: continue
        x = pd.Timestamp(x); end = pd.Timestamp(c["end"]) if c["end"] else LAST; nxt = tx.index[tx.index > x]; b = nxt[0] if len(nxt) else None
        after = tx[(tx.index >= x) & (tx.index <= end)]
        L.append(dict(more=round((after.min() / tx[x] - 1) * 100, 1), toTr=int((pd.Timestamp(c["trough"]) - x).days), closed=bool(c["end"]), r60=ret(b, 60), r250=ret(b, 250)))
    ref[str(l)] = summ(L)
cur = camps[-1]
D["foreign"] = dict(start=net.index[0].strftime("%Y-%m-%d"), lastD=net.index[-1].strftime("%Y-%m-%d"), last=round(float(net.iloc[-1])),
                    last5=round(float(net.tail(5).sum())), last20=round(float(s20.iloc[-1])), camps=camps, bt=bt, ref=ref, best="D")
P.write_text(json.dumps(D, ensure_ascii=False, separators=(",", ":"), default=lambda o: o.item()), encoding="utf-8")
print("外資 輪數", len(camps), "已結束", closedN)
for k, b in bt.items():
    print(f"{NAME[k]:24s} 出現 {b['n']}/{closedN} 再跌中位 {b.get('more')} 最慘 {b.get('worst')} 離谷底 {b.get('toTr')} 近底 {b.get('near')} 1年 {b.get('r250')}% 勝 {b.get('win')}%")
for l, b in ref.items():
    print(f"指數{l}%{'':18s} 出現 {b['n']}/{closedN} 再跌中位 {b.get('more')} 最慘 {b.get('worst')} 離谷底 {b.get('toTr')} 1年 {b.get('r250')}% 勝 {b.get('win')}%")
for r in camps: print(r["peak"], r["cum"], r["days"], r["worst"], r["worstD"], r["turn"], r["turnLag"])
for k in ("D", "B20"):
    for x in bt[k]["sig"]: print(k, x)
