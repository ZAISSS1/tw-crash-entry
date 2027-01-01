"""每日更新：抓 FinMind 最新日K → 重建 data.json → 推到 GitHub Pages。不印 token。
用法：python update_all.py          （全部）
      python update_all.py --no-push （只重建，不上傳）"""
import subprocess, sys, shutil, time, os, datetime as dt
from pathlib import Path
import requests, pandas as pd
ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"; SITE = Path(os.environ.get("SITE_DIR") or ROOT / "site")
CLOUD = bool(os.environ.get("GITHUB_ACTIONS"))
PY = sys.executable
LOG = ROOT / "update.log"
def log(*a):
    msg = f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] " + " ".join(str(x) for x in a)
    print(msg, flush=True); LOG.open("a", encoding="utf-8").write(msg + "\n")
sys.path.insert(0, str(ROOT))
from fetch_ind import IND, token
H = {"Authorization": f"Bearer {token()}"}
def get(ds, did):
    for k in range(3):
        try:
            r = requests.get("https://api.finmindtrade.com/api/v4/data", params={k: v for k, v in {"dataset": ds, "data_id": did, "start_date": "1990-01-01"}.items() if v}, headers=H, timeout=120)
            d = pd.DataFrame(r.json().get("data", []))
            if len(d): return d
        except Exception as e:
            log("重試", ds, did, type(e).__name__)
        time.sleep(3 * (k + 1))
    return None
def save(d, f):
    if d is None: log("抓不到，保留舊檔", f.name); return False
    old = len(pd.read_csv(f)) if f.exists() else 0
    if len(d) < old * 0.98: log("新資料比舊的少很多，保留舊檔", f.name, len(d), old); return False
    d.to_csv(f, index=False); return True

BASE = ["0050", "006208", "0056", "00878", "00631L", "2330", "2881", "2882", "2884", "2886", "2891", "2892", "5880", "2880", "2885",
        "2412", "3045", "4904", "0051", "0052", "0053", "0055", "0057", "00692", "00713", "00850", "00881", "00891", "00919", "00929",
        "00663L", "00675L", "00679B", "00687B"]
SYMS = list(dict.fromkeys(BASE + [s for v in IND.values() for s in v]))

def fetch():
    t = get("TaiwanStockPrice", "TAIEX"); save(t, DATA / "taiex.csv")
    save(get("TaiwanStockTotalReturnIndex", "TAIEX"), DATA / "taiex_tr.csv")
    save(get("TaiwanStockTotalMarginPurchaseShortSale", None), DATA / "margin_total.csv")
    save(get("TaiwanStockTotalInstitutionalInvestors", None), DATA / "inst_total.csv")
    save(get("USStockPrice", "^GSPC"), DATA / "spx.csv")
    last = pd.read_csv(DATA / "taiex.csv").date.max(); log("加權指數最新日", last)
    for s in SYMS:
        save(get("TaiwanStockPriceAdj", s), DATA / f"adj_{s}.csv")
        save(get("TaiwanStockPrice", s), DATA / f"raw_{s}.csv")
    return last

def baskets():
    from bt import load
    for syms, name in ((["2881", "2882", "2884", "2886", "2891", "2892", "2880", "2885"], "金融8檔等權"), (["2412", "3045", "4904"], "電信3檔等權")):
        P = {s: load(s) for s in syms}
        C = pd.DataFrame({s: p.close for s, p in P.items()}); O = pd.DataFrame({s: p.open for s, p in P.items()})
        C = C[C.index >= "2003-08-04"].dropna(); O = O.reindex(C.index)
        rc = (C / C.shift(1)).mean(axis=1).fillna(1); ro = (O / C.shift(1)).mean(axis=1).fillna(1)
        close = rc.cumprod() * 100; open_ = close.shift(1).fillna(100) * ro
        pd.DataFrame({"date": close.index, "open": open_.values, "close": close.values}).to_csv(DATA / f"adj_{name}.csv", index=False)

def build():
    nsf = Path(r"E:\Desktop\我的專案\台股國安基金\nsf_events.json")
    if nsf.exists(): shutil.copy2(nsf, ROOT / "nsf_events.json")     # 本機：同步國安基金資料給雲端用
    for f in ("web_data.py", "extras.py", "extras2.py", "margin.py", "foreign.py", "spx.py", "deep.py"):
        r = subprocess.run([PY, str(ROOT / f)], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
        if r.returncode: log(f, "失敗", r.stderr[-800:]); raise SystemExit(1)
        log(f, "完成")

SRC_FILES = ["bt.py", "web_data.py", "extras.py", "extras2.py", "margin.py", "foreign.py", "spx.py", "deep.py", "alert.py", "fetch_ind.py", "update_all.py", "nsf_events.json",
             "web/index.html", "web/icon.svg", "data/info.csv", "deploy/update.yml", "requirements.txt"]

def push(last):
    SITE.mkdir(exist_ok=True)
    for f in ("index.html", "data.json", "icon.svg"): shutil.copy2(ROOT / "web" / f, SITE / f)
    (SITE / ".nojekyll").write_text("")
    # 程式也放進網站 repo 的 _src/，GitHub Actions 每天在雲端跑（資料檔不上傳，雲端自己抓）
    for f in SRC_FILES:
        a, b = ROOT / f, SITE / "_src" / f
        if not a.exists() or a.resolve() == b.resolve(): continue
        b.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(a, b)
    wf = SITE / ".github/workflows/update.yml"; wf.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "deploy/update.yml", wf)
    (SITE / ".gitignore").write_text("_src/data/*\n!_src/data/info.csv\n_src/web/data.json\n_src/*.log\n__pycache__/\n", encoding="utf-8")
    if CLOUD:
        for k, v in (("user.name", "github-actions[bot]"), ("user.email", "41898282+github-actions[bot]@users.noreply.github.com")):
            subprocess.run(["git", "config", k, v], cwd=SITE)
    g = lambda *a: subprocess.run(["git", *a], cwd=SITE, capture_output=True, text=True, encoding="utf-8", errors="replace")
    # 每次只留一個 commit（data.json 10MB，避免歷史越來越大）
    g("checkout", "--orphan", "tmp"); g("add", "-A")
    r = g("commit", "-m", f"資料更新到 {last}" + ("（雲端）" if CLOUD else "（本機）"))
    g("branch", "-D", "main"); g("branch", "-m", "main")
    r = g("push", "-f", "origin", "main")
    log("推送", "成功" if r.returncode == 0 else "失敗 " + r.stderr[-400:])
    if r.returncode: raise SystemExit(1)

if __name__ == "__main__":
    log("=== 開始更新 ===")
    last = fetch(); baskets(); build()
    if "--no-push" not in sys.argv:
        r = subprocess.run([PY, str(ROOT / "alert.py")], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env={**os.environ, "PYTHONIOENCODING": "utf-8", "SITE_DIR": str(SITE)})
        log("提醒", (r.stdout + r.stderr).strip()[-600:] or "完成")
        push(last)
    log("=== 完成 ===")
