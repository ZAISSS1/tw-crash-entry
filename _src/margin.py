"""extras2.py 之後執行：全市場融資餘額（融資金額）
1. 每輪大跌：前高那天融資 → 谷底那天融資，降了多少；融資最低點在哪天
2. 回測：大跌中「融資從前高那天的水準降了 X%」第一次出現 → 隔天開盤買，離谷底多近、之後報酬
   （融資餘額當天晚上公布，所以只能隔天開盤進場，沒有偷看）"""
import json, numpy as np, pandas as pd
from pathlib import Path
from bt import load
ROOT = Path(__file__).resolve().parent
P = ROOT / "web/data.json"
D = json.load(open(P, encoding="utf-8"))
LAST = pd.Timestamp(D["asof"])
tx = pd.read_csv(ROOT / "data/taiex.csv", parse_dates=["date"]).set_index("date").close
tx = tx[tx.index <= LAST]
m = pd.read_csv(ROOT / "data/margin_total.csv", parse_dates=["date"])
m = m[m.name == "MarginPurchaseMoney"].set_index("date").TodayBalance.astype(float) / 1e8   # 億元
m = m[(m.index <= LAST) & m.index.isin(tx.index)]
E0 = pd.Timestamp("1990-01-01")
a50 = load("0050"); a50 = a50[a50.index <= LAST]
TH = [-10, -15, -20, -25, -30, -35, -40]

def ret(b, n):                                   # 0050 還原：b 開盤買，n 個交易日後收盤
    if b not in a50.index: return None
    p = a50.index.get_loc(b)
    return round((a50.close.iloc[p + n] / a50.open.iloc[p] - 1) * 100, 1) if p + n < len(a50) else None

camps, sig = [], {t: [] for t in TH}
for ci, c in enumerate(D["camps"]):
    pk, trd = pd.Timestamp(c["peak"]), pd.Timestamp(c["trough"])
    if pk < m.index[0] + pd.Timedelta(days=20): continue
    end = pd.Timestamp(c["end"]) if c["end"] else LAST
    m0 = m[:pk].iloc[-1]; mt = m[:trd].iloc[-1]; seg = m[(m.index >= pk) & (m.index <= end)]
    row = dict(camp=ci, peak=c["peak"], m0=round(m0), mt=round(mt), chg=round((mt / m0 - 1) * 100, 1),
               low=round(seg.min()), lowD=seg.idxmin().strftime("%Y-%m-%d"), lowChg=round((seg.min() / m0 - 1) * 100, 1),
               lag=int((seg.idxmin() - trd).days), ratio=round((mt / m0 - 1) * 100 / c["depth"], 2), closed=bool(c["end"]))
    camps.append(row)
    st = pd.Timestamp(c["start"])                 # 大跌開始（指數 −10%）之後才看融資
    seg2 = seg[seg.index >= st]
    for t in TH:
        hit = seg2[seg2 / m0 - 1 <= t / 100]
        if not len(hit): continue
        d = hit.index[0]; nxt = tx.index[tx.index > d]
        b = nxt[0] if len(nxt) else None
        after = tx[(tx.index >= d) & (tx.index <= end)]
        sig[t].append(dict(camp=ci, d=d.strftime("%Y-%m-%d"), tx=round(tx.at[d]), dd=round((tx.at[d] / c["refx"] - 1) * 100, 1),
                           more=round((after.min() / tx.at[d] - 1) * 100, 1), toTr=int((trd - d).days), closed=bool(c["end"]),
                           r60=ret(b, 60) if b is not None else None, r250=ret(b, 250) if b is not None else None,
                           t=b.strftime("%Y-%m-%d") if b is not None else None))
closedN = sum(r["closed"] for r in camps)
def summ(L):
    L2 = [x for x in L if x["closed"]]
    med = lambda k: float(np.median([x[k] for x in L2 if x[k] is not None])) if [x for x in L2 if x[k] is not None] else None
    r1 = [x["r250"] for x in L2 if x["r250"] is not None]
    return dict(n=len(L2), N=closedN, more=med("more"), worst=min([x["more"] for x in L2]) if L2 else None, toTr=med("toTr"),
                after=sum(x["toTr"] <= 0 for x in L2), near=sum(x["more"] > -5 for x in L2), r250=round(float(np.mean(r1)), 1) if r1 else None,
                win=round(sum(v > 0 for v in r1) / len(r1) * 100) if r1 else None, r60=med("r60"))
bt = {str(t): dict(summ(sig[t]), sig=sig[t]) for t in TH}
# 對照：指數跌幅觸發（同一段期間、同樣的輪）
ref = {}
cset = {r["camp"] for r in camps}
for l in D["levels"]:
    L = []
    for ci in cset:
        c = D["camps"][ci]; d = c["hits"].get(str(l))
        if not d: continue
        d = pd.Timestamp(d); end = pd.Timestamp(c["end"]) if c["end"] else LAST; nxt = tx.index[tx.index > d]; b = nxt[0] if len(nxt) else None
        after = tx[(tx.index >= d) & (tx.index <= end)]
        L.append(dict(camp=ci, more=round((after.min() / tx.at[d] - 1) * 100, 1), toTr=int((pd.Timestamp(c["trough"]) - d).days), closed=bool(c["end"]),
                      r60=ret(b, 60) if b is not None else None, r250=ret(b, 250) if b is not None else None))
    ref[str(l)] = summ(L)
# 組合條件：指數跌幅 ≤ xi 且 融資降幅 ≤ xm，同一天第一次同時成立
combo = {}
for xi in (-15, -20, -25):
    for xm in (-20, -25, -30, -35):
        L = []
        for r0 in camps:
            c = D["camps"][r0["camp"]]; pk = pd.Timestamp(c["peak"]); end = pd.Timestamp(c["end"]) if c["end"] else LAST
            m0 = m[:pk].iloc[-1]; s = tx[(tx.index >= pd.Timestamp(c["start"])) & (tx.index <= end)]
            ok = [d for d in s.index if s[d] / c["refx"] - 1 <= xi / 100 and d in m.index and m[d] / m0 - 1 <= xm / 100]
            if not ok: continue
            d = ok[0]; nxt = tx.index[tx.index > d]; b = nxt[0] if len(nxt) else None
            L.append(dict(camp=r0["camp"], d=d.strftime("%Y-%m-%d"), tx=round(tx.at[d]), mchg=round((m[d] / m0 - 1) * 100, 1),
                          more=round((s[s.index >= d].min() / s[d] - 1) * 100, 1), toTr=int((pd.Timestamp(c["trough"]) - d).days), closed=bool(c["end"]),
                          r60=ret(b, 60) if b is not None else None, r250=ret(b, 250) if b is not None else None, t=b.strftime("%Y-%m-%d") if b is not None else None))
        combo[f"{xi}|{xm}"] = dict(summ(L), sig=L)
# 融資線（週資料就夠，給圖用）：日期差分＋億元
mw = m.resample("W-FRI").last().dropna()
D["margin"] = dict(t=np.diff(np.r_[0, (mw.index - E0).days]).tolist(), v=mw.round(0).astype(int).tolist(),
                   start=m.index[0].strftime("%Y-%m-%d"), last=round(m.iloc[-1]), lastD=m.index[-1].strftime("%Y-%m-%d"),
                   camps=camps, bt=bt, ref=ref, th=TH, combo=combo, best="-20|-30")
txt = json.dumps(D, ensure_ascii=False, separators=(",", ":"), default=lambda o: o.item())
P.write_text(txt, encoding="utf-8")
print("融資 輪數", len(camps), "已結束", closedN)
for t in TH:
    b = bt[str(t)]; print(f"融資{t}%: 出現 {b['n']}/{closedN}  之後再跌中位 {b['more']}  最慘 {b['worst']}  離谷底中位 {b['toTr']} 天  已過谷底 {b['after']}  再跌<5% {b['near']}  1年 {b['r250']}% 勝 {b['win']}%")
for l, b in ref.items():
    print(f"指數{l}%: 出現 {b['n']}/{closedN}  再跌中位 {b['more']}  最慘 {b['worst']}  離谷底 {b['toTr']}  1年 {b['r250']}% 勝 {b['win']}%")
