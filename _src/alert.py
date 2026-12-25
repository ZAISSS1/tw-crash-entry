"""大跌分批觸發提醒：加權指數或 S&P 500 出現新的一批（含新一輪第 1 批）→ Bark 手機推播＋Gmail。
金鑰只從環境變數（GitHub Secrets：BARK_KEY、GMAIL_USER、GMAIL_APP_PASSWORD、MAIL_TO）或本機設定檔讀，不印出。
本機和雲端都會跑，用網站上的 alert_state.json 記錄已通知過的批次，不會重複通知。
用法：python alert.py            檢查並通知
      python alert.py --test     送一則測試通知（不記錄）"""
import json, os, sys, smtplib, urllib.request
from email.mime.text import MIMEText
from email.header import Header
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SITE = Path(os.environ.get("SITE_DIR") or ROOT / "site")
URL = "https://zaisss1.github.io/tw-crash-entry/"
STATE_URL = "https://raw.githubusercontent.com/ZAISSS1/tw-crash-entry/main/alert_state.json"
LOCAL_CFG = Path(r"C:\Users\ihave\Desktop\我的專案\外匯USDJPY\4-1_H4吞噬新聞提醒")   # 本機共用的 bark.txt、gmail.txt
LV = [-10, -15, -20, -25, -30]
WINDOW = 3          # 最近幾個交易日內的觸發都算（電腦沒開、雲端晚跑也補得到）


def log(*a):
    print("[提醒]", *a, flush=True)


def cfg():
    c = {k: os.environ.get(k, "").strip() for k in ("BARK_KEY", "GMAIL_USER", "GMAIL_APP_PASSWORD", "MAIL_TO")}
    fb, fg = LOCAL_CFG / "bark.txt", LOCAL_CFG / "gmail.txt"
    if not c["BARK_KEY"] and fb.exists():
        c["BARK_KEY"] = fb.read_text(encoding="utf-8").strip()
    if not c["GMAIL_USER"] and fg.exists():
        for line in fg.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                if v.strip() and not c.get(k.strip()): c[k.strip()] = v.strip()
    c["GMAIL_APP_PASSWORD"] = c["GMAIL_APP_PASSWORD"].replace(" ", "")
    fm = ROOT / "收件人.txt"          # 本機：一行一個信箱（或用逗號分隔），會跟 MAIL_TO 合併
    extra = [x.strip() for x in fm.read_text(encoding="utf-8").replace(chr(10), ",").split(",")] if fm.exists() else []
    to = [x.strip() for x in (c["MAIL_TO"] or c["GMAIL_USER"]).split(",")] + [x for x in extra if x and not x.startswith("#")]
    c["MAIL_TO"] = ",".join(dict.fromkeys(x for x in to if "@" in x))
    return c


def bark(c, title, body):
    if not c["BARK_KEY"]: log("沒有 Bark 金鑰，略過推播"); return False
    data = json.dumps(dict(device_key=c["BARK_KEY"], title=title, body=body, sound="alarm", level="critical", volume=8, call="1",
                           group="台股大跌進場", url=URL), ensure_ascii=False).encode("utf-8")
    try:
        urllib.request.urlopen(urllib.request.Request("https://api.day.app/push", data=data,
                               headers={"Content-Type": "application/json; charset=utf-8"}), timeout=20)
        log("Bark 已推播"); return True
    except Exception as e:
        log("Bark 失敗", type(e).__name__); return False


def mail(c, subj, body):
    if not (c["GMAIL_USER"] and c["GMAIL_APP_PASSWORD"]): log("沒有 Gmail 設定，略過寄信"); return False
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = Header(subj, "utf-8"); msg["From"] = c["GMAIL_USER"]; msg["To"] = c["GMAIL_USER"]   # 其他收件人用密件副本，彼此看不到信箱
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
            s.login(c["GMAIL_USER"], c["GMAIL_APP_PASSWORD"])
            to = [x for x in c["MAIL_TO"].split(",") if x]
            s.sendmail(c["GMAIL_USER"], to, msg.as_string())
        log(f"Gmail 已寄出（{len(to)} 位收件人）"); return True
    except Exception as e:
        log("Gmail 失敗", type(e).__name__); return False


def dates(o):
    out, n = [], 0
    for d in o["t"]:
        n += d; out.append(n)
    import datetime as dt
    e0 = dt.date(1990, 1, 1)
    return [(e0 + dt.timedelta(days=x)).isoformat() for x in out]


def events(D):
    ev = []
    for mkt, name, ser, camps in (("taiex", "加權指數", D["taiex"], D["camps"]),
                                  ("spx", "美國 S&P 500", D.get("spx"), (D.get("spx") or {}).get("camps", []))):
        if not ser or not camps: continue
        T = dates(ser); C = ser["c"]; recent = set(T[-WINDOW:])
        closed = [c for c in camps if c["end"]]
        prob = {l: round(sum(str(l) in c["hits"] for c in closed) / len(closed) * 100) for l in LV}
        for ci, c in enumerate(camps):
            for l, d in c["hits"].items():
                if d not in recent: continue
                k = LV.index(int(l)) + 1; ref = c.get("refx") or c["ref"]
                px = ref * (1 + int(l) / 100)   # 觸發價（盤中碰到）
                nxt = [x for x in LV if str(x) not in c["hits"]]
                ev.append(dict(key=f"{mkt}|{c['peak']}|{l}", mkt=mkt, name=name, k=k, lvl=int(l), d=d, px=px, ref=ref, peak=c["peak"],
                               new=(k == 1), prob=prob[int(l)], nxt=nxt[0] if nxt else None,
                               nxtPx=ref * (1 + nxt[0] / 100) if nxt else None, nxtProb=prob[nxt[0]] if nxt else None, last=C[-1], lastD=T[-1]))
    return ev


def text(e):
    f = lambda v: f"{v:,.0f}" if e["mkt"] == "taiex" else f"{v:,.2f}"
    title = f"{'🔴 新一輪大跌！' if e['new'] else '🔴 '}{e['name']} 第{e['k']}批觸發（{e['lvl']}%）"
    lines = [f"{e['d']} 盤中碰到 {f(e['px'])}，比前高 {f(e['ref'])}（{e['peak']}）跌 {e['lvl'] * -1}%",
             f"→ 下一個交易日開盤買第{e['k']}批（歷史出現機率 {e['prob']}%）"]
    if e["nxt"] is not None:
        lines.append(f"下一批：第{e['k'] + 1}批 {e['nxt']}% ≈ {f(e['nxtPx'])}（歷史機率 {e['nxtProb']}%）")
    if e["lastD"] != e["d"]:
        lines.append(f"最新 {e['lastD']} 收盤 {f(e['last'])}")
    lines += [URL, "※ 歷史統計，有存活者偏差，不代表未來，不是投資建議。"]
    return title, "\n".join(lines)


def load_state():
    s = set()
    for u in (STATE_URL, URL + "alert_state.json"):
        try:
            s |= set(json.loads(urllib.request.urlopen(u + "?n=" + str(os.getpid()), timeout=20).read().decode("utf-8")).get("sent", [])); break
        except Exception as e:
            log("讀不到線上紀錄", type(e).__name__)
    p = SITE / "alert_state.json"
    if p.exists():
        try: s |= set(json.loads(p.read_text(encoding="utf-8")).get("sent", []))
        except Exception: pass
    return s


def main():
    c = cfg()
    if "--test" in sys.argv:
        t, b = "【測試】台股大跌進場工具 提醒", "這是測試通知。之後加權指數或 S&P 500 出現新的一批（含新一輪第 1 批）時，會這樣通知你。\n" + URL
        bark(c, t, b); mail(c, t, b); return
    D = json.load(open(ROOT / "web/data.json", encoding="utf-8"))
    sent = load_state()
    new = [e for e in events(D) if e["key"] not in sent]
    if not new: log("沒有新的觸發")
    for e in sorted(new, key=lambda x: (x["mkt"], x["d"], x["k"])):
        t, b = text(e); log("通知", e["key"])
        ok = bark(c, t, b); ok = mail(c, t, b) or ok
        if ok: sent.add(e["key"])
    SITE.mkdir(exist_ok=True)
    (SITE / "alert_state.json").write_text(json.dumps(dict(sent=sorted(sent)), ensure_ascii=False, indent=0), encoding="utf-8")


if __name__ == "__main__":
    main()
