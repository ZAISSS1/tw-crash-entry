"""網站資料：加權指數＋各標的日K（未還原真實股價）、歷年大跌輪次、平均5批進場點、歷年各標的報酬排行 → web/data.js"""
import json
import numpy as np
import pandas as pd
import bt
from bt import TX, TXL, HI, load, run, stats, buy_hold, BUY_FEE
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LEVELS = [-.10, -.15, -.20, -.25, -.30]
NAMES = {"0050": "元大台灣50", "006208": "富邦台50", "0051": "元大中型100", "0057": "富邦摩台", "00692": "富邦公司治理", "00850": "元大ESG永續",
         "0056": "元大高股息", "00878": "國泰永續高股息", "00713": "元大高息低波", "00919": "群益精選高息", "00929": "復華科技優息",
         "0052": "富邦科技", "0053": "元大科技市值", "0055": "元大MSCI金融", "00881": "國泰科技龍頭", "00891": "中信關鍵半導體",
         "00631L": "元大台灣50正2", "00663L": "國泰加權正2", "00675L": "富邦加權正2", "00679B": "元大美債20年", "00687B": "國泰20年美債",
         "2330": "台積電", "2881": "富邦金", "2882": "國泰金", "2884": "玉山金", "2886": "兆豐金", "2891": "中信金", "2892": "第一金",
         "2880": "華南金", "2885": "元大金", "5880": "合庫金", "2412": "中華電", "3045": "台灣大", "4904": "遠傳",
         "金融8檔等權": "金融8檔平均", "電信3檔等權": "電信3檔平均"}
GROUP = {"2330": "個股",
         "金融8檔等權": "組合", "電信3檔等權": "組合"}
for s in ["2881", "2882", "2884", "2886", "2891", "2892", "2880", "2885", "5880"]:
    GROUP[s] = "金融"
for s in ["2412", "3045", "4904"]:
    GROUP[s] = "電信"
for g, ss in {"市值型": ["0050", "006208", "0051", "0057", "00692", "00850"], "高股息": ["0056", "00878", "00713", "00919", "00929"],
              "產業型": ["0052", "0053", "0055", "00881", "00891"], "槓桿": ["00631L", "00663L", "00675L"], "美債": ["00679B", "00687B"]}.items():
    for x in ss:
        GROUP[x] = g
LAST = TX.index[-1]

# ---------- 大跌輪次 ----------
taiex = pd.read_csv(ROOT / "data/taiex.csv", parse_dates=["date"]).set_index("date")
camps, ref, cur = [], None, None
for d in TX.index:
    t, h, tl = TX.at[d], HI.at[d], TXL.at[d]
    if ref is None and tl <= h * .9:
        ref = h
        cur = dict(ref=h, start=d, end=None, hits={}, peak=TX[:d][TX[:d] == h].index[-1])
        camps.append(cur)
    elif ref is not None and t >= h:
        cur["end"] = d; ref = None
    if ref is not None:
        for l in LEVELS:
            if l not in cur["hits"] and tl / ref - 1 <= l:
                cur["hits"][l] = d
for c in camps:
    seg = TXL[c["peak"]:(c["end"] or LAST)]   # 最深＝盤中最低
    c["trough"], c["low"] = seg.idxmin(), seg.min()

# ---------- 各標的 ----------
SPLITS = {"0050": ["2025-06-18"], "00631L": ["2026-03-31"], "0052": ["2025-11-26"], "00663L": ["2025-06-11"]}


def raw(sym):
    if sym.endswith("等權"):
        d = load(sym)
        return d.assign(max=d[["open", "close"]].max(axis=1), min=d[["open", "close"]].min(axis=1)), True
    d = pd.read_csv(ROOT / f"data/raw_{sym}.csv", parse_dates=["date"]).set_index("date")
    d = d[(d.close > 0) & (d.open > 0)][["open", "max", "min", "close", "Trading_Volume"]].astype(float)
    for day in SPLITS.get(sym, []):            # 股票分割：分割前價格 ÷ 倍數，圖才連續（網站常見做法）
        prev = d.close[d.index < day].iloc[-1]
        f = round(prev / d.open.at[pd.Timestamp(day)])
        m = d.index < day
        d.loc[m, ["open", "max", "min", "close"]] /= f
        d.loc[m, "Trading_Volume"] *= f
    return d, False

D = lambda x: x.strftime("%Y-%m-%d")
E0 = pd.Timestamp("1990-01-01")
dt = lambda idx: np.diff(np.r_[0, (idx - E0).days]).tolist()   # 日期：1990-01-01 起天數的差分
inst, markers = {}, {}
for s in NAMES:
    r, is_idx = raw(s)
    a = load(s).close
    r = r[r.index <= LAST]
    inst[s] = dict(name=NAMES[s], group=GROUP[s], index=is_idx, start=D(r.index[0]),
                   t=dt(r.index), o=r.open.round(2).tolist(), h=r["max"].round(2).tolist(),
                   l=r["min"].round(2).tolist(), c=r.close.round(2).tolist(),
                   v=(r.Trading_Volume / 1000).round(0).astype(int).tolist() if "Trading_Volume" in r else None)
    mk = []
    for ci, c in enumerate(camps):
        for k, l in enumerate(LEVELS):
            d = c["hits"].get(l)
            if d is None:
                continue
            nxt = a.index[a.index > d]
            if not len(nxt) or nxt[0] < a.index[0] or d < a.index[0]:
                continue
            b = nxt[0]
            ob = load(s).open.at[b]
            pos = a.index.get_loc(b)
            r1 = a.iloc[pos + 250] / ob - 1 if pos + 250 < len(a) else None
            r3 = a.iloc[pos + 750] / ob - 1 if pos + 750 < len(a) else None
            rn = a.iloc[-1] / ob - 1
            px = r.open.at[b] if b in r.index else None
            mk.append(dict(camp=ci, k=k + 1, lvl=int(l * 100), sig=D(d), t=D(b), px=None if px is None else round(px, 2),
                           r1=None if r1 is None else round(r1 * 100, 1), r3=None if r3 is None else round(r3 * 100, 1),
                           rn=round(rn * 100, 1)))
    markers[s] = mk

# ---------- 排行：分 3/4/5 批 × 同期（2003/2008/2014/2017）與各自上市起 ----------
FLOOR = "2003-07-01"
def one(s, start, plan):
    bt.START[s] = start
    L, T = run(s, plan, "E1抱著不賣"); st = stats(L, 1e6)
    return dict(sym=s, cagr=float(st["年化報酬"][:-1]), dd=float(st["帳戶最大回撤"][:-1]), end=st["最後資產萬"], yrs=st["年數"])
rank = {}
for N in (3, 4, 5):
    plan = f"{N}批"; R = {}
    for tag, start in (("c2003", "2003-08-04"), ("c2008", "2008-03-03"), ("c2014", "2014-11-03"), ("c2017", "2017-10-02")):
        R[tag] = sorted([one(s, start, plan) for s in NAMES if pd.Timestamp(inst[s]["start"]) <= pd.Timestamp(start)], key=lambda x: -x["cagr"])
    own = []
    for s in NAMES:
        st0 = max(pd.Timestamp(inst[s]["start"]), pd.Timestamp(FLOOR)).strftime("%Y-%m-%d")
        x = one(s, st0, plan); sb = stats(buy_hold(s), 1e6)
        own.append(dict(x, start=st0[:7], bh=float(sb["年化報酬"][:-1]), bhDD=float(sb["帳戶最大回撤"][:-1])))
    R["own"] = sorted(own, key=lambda x: -x["cagr"])
    rank[N] = R
    print(N, "批完成")

camps_out = [dict(peak=D(c["peak"]), ref=round(c["ref"]), refx=round(float(c["ref"]), 2), start=D(c["start"]), end=D(c["end"]) if c["end"] is not None else None,
                  trough=D(c["trough"]), low=round(c["low"]), depth=round((c["low"] / c["ref"] - 1) * 100, 1),
                  hits={str(int(k * 100)): D(v) for k, v in c["hits"].items()}) for c in camps]
tx = taiex[taiex.index <= LAST]
out = dict(asof=D(LAST), levels=[int(l * 100) for l in LEVELS], camps=camps_out,
           taiex=dict(name="加權指數", group="指數", index=False, start=D(tx.index[0]), t=dt(tx.index),
                      o=tx.open.round(0).tolist(), h=tx["max"].round(0).tolist(), l=tx["min"].round(0).tolist(),
                      c=tx.close.round(0).tolist(), v=(tx.Trading_money / 1e8).round(0).astype(int).tolist()),
           inst=inst, markers=markers, rank=rank)
(ROOT / "web").mkdir(exist_ok=True)
(ROOT / "web/data.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print("data.json", round((ROOT / "web/data.json").stat().st_size / 1e6, 2), "MB")
for N in (3, 4, 5):
    for tag in ("c2003", "c2008", "c2017"):
        r = rank[N][tag]; print(N, tag, len(r), round(np.mean([x["cagr"] for x in r]), 2), [(x["sym"], x["cagr"]) for x in r[:6]])
