"""各產業代表股（還原＋未還原日K）。不印 token。已有的檔案略過。"""
import requests, pandas as pd, time
from pathlib import Path
import os
TOKEN_FILE = r"E:\Desktop\我的專案\finmind_token.txt"
def token():                                   # 雲端（GitHub Actions）用環境變數，本機讀檔；都不印出來
    return os.environ.get("FINMIND_TOKEN") or open(TOKEN_FILE, encoding="utf-8").read().strip()
OUT = Path(__file__).resolve().parent / "data"
IND = {"半導體": ["2330", "2454", "2303", "2379", "3034"], "電腦代工": ["2317", "2382", "2357", "2395", "2301"],
       "電子零組件": ["2308", "2327", "3037", "2383"], "光電": ["3008", "2409", "3406"], "網通": ["2345", "6285"],
       "電子通路": ["2347", "3702", "3036"], "金融": ["2881", "2882", "2884", "2885", "2886", "2891", "2892", "2880", "5880"],
       "電信": ["2412", "3045", "4904"], "航空": ["2618", "2610"], "航運": ["2603", "2609", "2615", "2606"],
       "塑化": ["1301", "1303", "1326", "6505"], "鋼鐵": ["2002", "2027", "2006"], "水泥": ["1101", "1102"],
       "食品": ["1216", "1227", "1210"], "零售": ["2912", "2903", "8454"], "汽車": ["2207", "2201", "1319"],
       "紡織成衣": ["1402", "1476", "1477"], "運動鞋": ["9910", "9904"], "電機機械": ["1504", "1519", "2049", "1590"],
       "橡膠輪胎": ["2105", "2103"], "營建": ["2542", "5534", "2501"], "觀光餐飲": ["2707", "2727"], "生技醫療": ["1707", "1760", "1789"]}
if __name__ == "__main__":
    H = {"Authorization": f"Bearer {token()}"}
    for g, ss in IND.items():
        for s in ss:
            for ds, pre in (("TaiwanStockPriceAdj", "adj"), ("TaiwanStockPrice", "raw")):
                f = OUT / f"{pre}_{s}.csv"
                if f.exists() and f.stat().st_size > 1000: continue
                r = requests.get("https://api.finmindtrade.com/api/v4/data", params={"dataset": ds, "data_id": s, "start_date": "1990-01-01"}, headers=H, timeout=120)
                d = pd.DataFrame(r.json().get("data", [])); d.to_csv(f, index=False)
                print(g, s, pre, len(d), d.date.min() if len(d) else "-", flush=True)
