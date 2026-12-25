"""第 6 批之後（−35% 起每 5% 一批）的歷史機率與價位，以及「這一波跟哪一年最像」相似度 → data.json 的 deep、sim
歷史統計，有存活者偏差，不代表未來，不是投資建議。"""
import json, datetime as dt
import numpy as np
from pathlib import Path

ROOT = Path(__file__).resolve().parent
P = ROOT / "web/data.json"
D = json.load(open(P, encoding="utf-8"))
E0 = dt.date(1990, 1, 1)


def series(s):
    ds = [str(E0 + dt.timedelta(days=int(x))) for x in np.cumsum(s["t"])]
    return ds, np.array(s["c"], float), np.array(s["l"], float)


def build(name, s, camps):
    ds, C, Lo = series(s)
    Lo = np.where((Lo > 0) & (Lo <= C), Lo, C)
    ix = {d: i for i, d in enumerate(ds)}
    pos = lambda d: ix[d] if d in ix else next(i for i, x in enumerate(ds) if x >= d)
    cur = camps[-1]; active = cur.get("end") is None
    ref = cur.get("refx") or cur["ref"]
    closed = [c for c in camps if c.get("end")]
    N = len(closed)
    n30 = sum(c["depth"] <= -30 for c in closed)
    # ---- 第 6 批之後 ----
    deep, lv = [], -35
    while True:
        hit = [c for c in closed if c["depth"] <= lv]
        price = ref * (1 + lv / 100)
        hd = None
        if active and cur["depth"] <= lv:
            p0 = pos(cur["peak"]); k = next(i for i in range(p0, len(C)) if Lo[i] <= price); hd = ds[k]
        deep.append(dict(k=len(deep) + 6, lvl=lv, px=round(price, 2), n=len(hit), N=N, prob=round(len(hit) / N * 100, 1),
                         cond=round(len(hit) / n30 * 100) if n30 else None, years=[c["peak"][:4] for c in hit], hit=hd))
        if len(hit) == 0: break
        lv -= 5
        if lv < -80: break
    # ---- 相似度 ----
    p = pos(cur["peak"]); n = len(C) - 1 - p
    cp = C[p:] / C[p] - 1
    scale = max(np.mean(np.abs(cp)), 0.03)
    sims = []
    for c in camps[:-1]:
        q = pos(c["peak"])
        if q + n >= len(C): continue
        path = C[q:q + n + 1] / C[q] - 1
        rmse = float(np.sqrt(np.mean((path - cp) ** 2)))
        end = pos(c["end"]) if c.get("end") else len(C) - 1
        more = float(min(Lo[q + n:end + 1].min() / C[q + n] - 1, 0)) * 100 if end >= q + n else 0.0
        r1 = (C[q + n + 250] / C[q + n] - 1) * 100 if q + n + 250 < len(C) else None
        sims.append(dict(peak=c["peak"], year=c["peak"][:4], sim=round(max(0.0, 1 - rmse / scale) * 100), rmse=round(rmse * 100, 1),
                         same=round(path[-1] * 100, 1), depth=c["depth"], more=round(more, 1), r1=None if r1 is None else round(r1, 1),
                         batches=len(c["hits"]), deeper=sum(1 for d in deep if c["depth"] <= d["lvl"]), end=c.get("end")))
    sims.sort(key=lambda x: -x["sim"])
    return dict(name=name, ref=round(ref, 2), peak=cur["peak"], active=active, depth=cur["depth"], days=n, now=round(C[-1] / C[p] * 100 - 100, 1),
                nClosed=N, n30=n30, deep=deep), sims[:8]


D["deep"], D["sim"] = {}, {}
for k, name, s, camps in (("taiex", "加權指數", D["taiex"], D["camps"]), ("spx", "美國 S&P 500", D["spx"], D["spx"]["camps"])):
    D["deep"][k], D["sim"][k] = build(name, s, camps)
    print(name, "到第5批", D["deep"][k]["n30"], "/", D["deep"][k]["nClosed"])
    for d in D["deep"][k]["deep"][:6]: print(f"  第{d['k']}批 {d['lvl']}% {d['px']:,.0f} 機率 {d['prob']}% 條件 {d['cond']}% {d['years']} {d['hit'] or ''}")
    for x in D["sim"][k][:5]: print(f"  像{x['year']} 相似度{x['sim']}% 最深{x['depth']}% 之後再跌{x['more']}% 1年{x['r1']}")
json.dump(D, open(P, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), default=lambda o: o.item())
