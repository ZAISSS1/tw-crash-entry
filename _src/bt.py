"""台股大跌分批買進回測（照 預先登記.md）。"""
import numpy as np
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parent
END = TX_END = None  # 由下方資料最後一天決定
_T = pd.read_csv(ROOT / "data/taiex.csv", parse_dates=["date"]).set_index("date")
TX = _T.close
TXL = _T["min"].where((_T["min"] > 0) & (_T["min"] <= _T.close), _T.close)   # 盤中最低（觸發用：盤中碰到就算）
HI = TX.rolling(250, min_periods=1).max()
END = TX.index[-1].strftime("%Y-%m-%d")       # 資料最後一天（每日更新後自動變）
CASH_R = 0.01 / 250
BUY_FEE, SELL_FEE = 0.001425, 0.001425
SCHED = {
    "A平均5批": ([-.10, -.15, -.20, -.25, -.30], [.2] * 5),
    "B金字塔": ([-.10, -.20, -.30, -.40, -.50], [.10, .15, .20, .25, .30]),
    "C只買熊市": ([-.20, -.25, -.30, -.35, -.40], [.2] * 5),
    "D一次買-20%": ([-.20], [1.0]),
    "5批": ([-.10, -.15, -.20, -.25, -.30], [.2] * 5),
    "4批": ([-.10, -.15, -.20, -.25], [.25] * 4),
    "4批寬": ([-.10, -.20, -.30, -.40], [.25] * 4),
    "3批": ([-.10, -.15, -.20], [1 / 3] * 3),
    "3批寬": ([-.10, -.20, -.30], [1 / 3] * 3),
    "1批-10%": ([-.10], [1.0]),
}
EXITS = ["E1抱著不賣", "E2回前高賣", "E3賺30%賣", "E4賺50%賣"]
START = {"0050": "2003-07-01", "006208": "2012-07-18", "0056": "2007-12-27", "00878": "2020-07-21", "00631L": "2014-11-03", "2330": "2003-07-01"}


def load(sym):
    d = pd.read_csv(ROOT / f"data/adj_{sym}.csv", parse_dates=["date"]).set_index("date")
    d = d[(d.close > 0) & (d.open > 0)][["open", "close"]]
    if not sym.endswith(("L", "B")):                   # 減資、未還原造成的假跳動（超過當時漲跌停）→ 當天報酬設 0
        r = d.close.pct_change().fillna(0)
        lim = pd.Series(0.075, index=d.index).where(d.index < "2015-06-01", 0.105)
        bad = r.abs() > lim
        if bad.any():
            ratio = (1 + r.where(~bad, 0)).cumprod() / (1 + r).cumprod()
            d = d.mul(ratio, axis=0)
    return d


def run(sym, sched, exit_rule, capital=1_000_000):
    px = load(sym)
    px = px[(px.index >= START[sym]) & (px.index <= END)]
    tax = 0.003 if sym == "2330" else 0.001
    lv, wt = SCHED[sched]
    cash, sh, cost_basis = float(capital), 0.0, 0.0
    camp = None            # 目前這一輪：dict(ref, done=set(), stopped)
    pending = []           # 隔天開盤要買的金額
    sell_next = False
    log, trades = [], []
    dates = px.index
    for i, d in enumerate(dates):
        o, c = px.open.iloc[i], px.close.iloc[i]
        if i > 0:
            cash *= 1 + CASH_R
        # 開盤執行前一天的指令
        if sell_next and sh > 0:
            amt = sh * o * (1 - SELL_FEE - tax)
            trades.append(dict(日期=d.date(), 動作="賣出", 價格=round(o, 2), 金額=round(amt), 報酬=round(amt / cost_basis - 1, 4)))
            cash += amt; sh = 0.0; cost_basis = 0.0
        sell_next = False
        for amt in pending:
            amt = min(amt, cash)
            if amt <= 0:
                continue
            sh += amt * (1 - BUY_FEE) / o; cash -= amt; cost_basis += amt
            trades.append(dict(日期=d.date(), 動作="買進", 價格=round(o, 2), 金額=round(amt), 報酬=np.nan))
        pending = []
        # 收盤後判斷（用加權指數；盤中最低碰到價位就算觸發，隔天開盤買）
        if d in TX.index:
            tx, hi, tl = TX.at[d], HI.at[d], TXL.at[d]
            if camp is None:
                if tl <= hi * 0.90:
                    camp = dict(ref=hi, done=set(), stopped=False)
            elif tx >= hi:
                camp = None          # 再創 250 日新高 → 這一輪結束
                if exit_rule == "E2回前高賣" and sh > 0:
                    sell_next = True
            if camp is not None:
                dd = tl / camp["ref"] - 1
                if exit_rule == "E2回前高賣" and sh > 0 and tx >= camp["ref"]:
                    sell_next = True; camp["stopped"] = True
                if not camp["stopped"]:
                    for k, (l, w) in enumerate(zip(lv, wt)):
                        if k not in camp["done"] and dd <= l:
                            camp["done"].add(k)
                            pending.append(w * capital)
        if exit_rule in ("E3賺30%賣", "E4賺50%賣") and sh > 0:
            tgt = 1.3 if exit_rule == "E3賺30%賣" else 1.5
            if sh * c >= cost_basis * tgt:
                sell_next = True
                if camp is not None:
                    camp["stopped"] = True
        log.append((d, cash, sh * c))
    L = pd.DataFrame(log, columns=["date", "cash", "stock"]).set_index("date")
    L["total"] = L.cash + L.stock
    return L, pd.DataFrame(trades)


def stats(L, capital):
    v = L.total
    yrs = (v.index[-1] - v.index[0]).days / 365.25
    mdd = (v / v.cummax() - 1).min()
    return dict(最後資產萬=round(v.iloc[-1] / 1e4, 1), 年化報酬=f"{((v.iloc[-1] / capital) ** (1 / yrs) - 1) * 100:.1f}%",
                帳戶最大回撤=f"{mdd * 100:.1f}%", 平均持股比例=f"{(L.stock / L.total).mean() * 100:.0f}%", 年數=round(yrs, 1))


def buy_hold(sym, capital=1_000_000):
    px = load(sym)
    px = px[(px.index >= START[sym]) & (px.index <= END)]
    sh = capital * (1 - BUY_FEE) / px.open.iloc[0]
    L = pd.DataFrame({"cash": 0.0, "stock": sh * px.close}); L["total"] = L.stock
    return L


if __name__ == "__main__":
    rows = []
    for sym in START:
        bh = buy_hold(sym)
        rows.append(dict(標的=sym, 分批="第一天全買", 出場="抱著不賣", **stats(bh, 1e6), 買進次數=1, 賣出次數=0))
        for s in SCHED:
            for e in EXITS:
                L, T = run(sym, s, e)
                nb = int((T.動作 == "買進").sum()) if len(T) else 0
                ns = int((T.動作 == "賣出").sum()) if len(T) else 0
                rows.append(dict(標的=sym, 分批=s, 出場=e, **stats(L, 1e6), 買進次數=nb, 賣出次數=ns))
    R = pd.DataFrame(rows)
    R.to_pickle(ROOT / "summary.pkl")
    pd.set_option("display.width", 220); pd.set_option("display.max_rows", 200)
    print(R.to_string(index=False))
