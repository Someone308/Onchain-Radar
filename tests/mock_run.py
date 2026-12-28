"""Offline run of the whole pipeline with synthetic API answers shaped like the real ones.
Usage: python tests/mock_run.py  (writes docs/data/latest.json and data/state.json)"""
import os, sys, random, time, datetime as dt, json
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "radar"))
import collect

random.seed(1)
NOW = int(time.time()) // 86400 * 86400
CH = [("Ethereum", "ethereum", "ETH", 31485e6), ("Solana", "solana", "SOL", 3983e6), ("Base", None, None, 3816e6),
      ("Robinhood Chain", None, None, 955e6), ("Ink", None, None, 698e6), ("Elysium", "kinetiq", "KNTQ", 15.9e6),
      ("Starknet", "starknet", "STRK", 32e6), ("Arc", None, None, 570e6)]


def series(n, base, drift=0.0):
    v, out = base, []
    for i in range(n):
        v *= 1 + drift + random.uniform(-.05, .05)
        out.append(v)
    return out


def fake(url, body=None, **k):
    time.sleep(0)
    if body is not None:  # eth rpc
        m = body["method"]
        if m == "eth_getBalance":
            return {"result": hex(int(random.uniform(1e3, 5e5) * 1e18))}
        d = body["params"][0]["data"]
        if d == "0xb682c444":
            return {"result": "0x" + "0" * 64}
        return {"result": hex(int(random.uniform(1e6, 5e8) * 1e6))}
    if url.endswith("/v2/chains"):
        return [{"name": n, "gecko_id": g, "tokenSymbol": s, "tvl": t} for n, g, s, t in CH]
    if "stablecoins.llama.fi" in url:
        return {"peggedAssets": [{"chainCirculating": {n: {"current": {"peggedUSD": t}, "circulatingPrevDay": {"peggedUSD": t * .99},
                "circulatingPrevWeek": {"peggedUSD": t * (0.8 if n == "Ink" else 1.01)}, "circulatingPrevMonth": {"peggedUSD": t * .9}} for n, _, _, t in CH}}]}
    if "coins.llama.fi/percentage" in url:
        return {"coins": {"coingecko:" + (g or "ethereum"): random.uniform(-25, 10) for _, g, _, _ in CH}}
    if "historicalChainTvl" in url:
        return [{"date": NOW - (90 - i) * 86400, "tvl": v} for i, v in enumerate(series(91, 5e8))]
    if "/overview/dexs/" in url:
        return {"totalDataChart": [[NOW - (90 - i) * 86400, v] for i, v in enumerate(series(91, 1e8))]}
    if "/overview/fees" in url:
        return {"protocols": [
            {"name": "Pons V3", "slug": "pons-v3", "category": "Launchpad", "total24h": 64000, "total7d": 340000, "total30d": 410000, "change_7dover7d": 367},
            {"name": "NewPad", "slug": "newpad", "category": "Launchpad", "total24h": 45000, "total7d": 90000, "total30d": 90000, "change_7dover7d": None},
            {"name": "Montra", "slug": "montra", "category": "Launchpad", "total24h": 40000, "total7d": 250000, "total30d": 5.3e6, "change_7dover7d": -80},
            {"name": "Dex", "slug": "dex", "category": "Dexs", "total30d": 1e6}]}
    if "/summary/fees/" in url:
        slug = url.split("/summary/fees/")[1].split("?")[0]
        chain = {"pons-v3": "Robinhood Chain", "newpad": "Ink", "montra": "Elysium"}[slug]
        start = {"pons-v3": 18, "newpad": 5, "montra": 42}[slug]
        vals = {"montra": [780000] * 5 + [36000] * 37}.get(slug) or [60000] * start
        tc = [[NOW - (start - i) * 86400, v] for i, v in enumerate(vals[:start])]
        return {"url": "https://example.org", "totalDataChart": tc,
                "totalDataChartBreakdown": [[t, {chain: {slug: v}}] for t, v in tc]}
    if "ethbeat" in url:
        if "/tokens" in url:
            return [{"symbol":"USDe","valueUsd":5e8,"source":"external","bridgedUsing":{"bridges":[{"name":"Layer Zero v2 OFT"}]}},{"symbol":"ETH","valueUsd":4e7,"source":"canonical"}]
        return [{"timestamp":NOW-(30-i)*86400,"totalTvs":5e8+i*1e7,"bySource":{"native":1e6,"canonical":4e7,"external":4e8+i*1e7},"byCategory":{"stablecoins":4e8+i*1e7,"eth":4e7},"ethPrice":1600} for i in range(31)]
    if "prices/current" in url:
        return {"coins":{"coingecko:ethereum":{"price":1600}}}
    if "/ohlcv/" in url:
        now=NOW;base=random.uniform(0.0001,1);mult=random.choice([1,1,3,6])
        return {"data":{"attributes":{"ohlcv_list":[[now-(30-i)*86400,0,0,0,base*(1+(mult-1)*i/30)*random.uniform(.9,1.1),random.uniform(1e4,1e6)] for i in range(31)][::-1]}}}
    if "geckoterminal" in url:
        net = url.split("/networks/")[1].split("/")[0]
        data = []
        for i in range(20):
            dex = random.choice(["uniswap-v3-x", "pons-v3", "inkyswap", "newfun-" + net])
            data.append({"attributes": {"address": f"0x{net}{i:03d}{random.randint(0,999)}", "name": f"TOK{i} / WETH",
                         "reserve_in_usd": str(random.uniform(1e3, 1e5)), "volume_usd": {"h24": str(random.uniform(0, 1e5))},
                         "transactions": {"h24": {"buys": 30, "sells": 20, "buyers": random.randint(0, 60)}},
                         "market_cap_usd": None, "fdv_usd": str(random.uniform(1e4, 2e6)),
                         "price_change_percentage": {"h24": "12.5"},
                         "pool_created_at": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=random.uniform(1, 200))).isoformat()},
                         "relationships": {"dex": {"data": {"id": dex}}}})
        inc=[]
        for i,d in enumerate(data):
            d["relationships"]["base_token"]={"data":{"id":f"{net}_0xtok{i}"}}
            d["attributes"]["market_cap_usd"]=str(random.uniform(1e4,5e6))
            inc.append({"id":f"{net}_0xtok{i}","attributes":{"symbol":random.choice(["WETH",f"MEME{i}",f"CAT{i}"]),"name":f"Token {i}"}})
        return {"data": data,"included":inc}
    if "telegram" in url:
        return {"ok": True}
    raise RuntimeError("unmocked " + url)


collect.FETCH = fake
collect.CFG["gecko"]["sleep_sec"] = 0
collect.CFG["tokens"]["sleep_sec"] = 0
os.environ["RADAR_FORCE_HEAVY"] = "1"
collect.main()
collect.main()  # second run: venues seeded, alerts dedup
d = json.load(open(collect.OUT_PATH))
print("chains", len(d["chains"]), "lps", len(d["launchpads"]), "gecko", {k: len(v["dexes"]) for k, v in d["gecko"].items()})
print("tokens",{k:(len(v["tokens"]),v["winners14"],v["breadth"][-3:]) for k,v in d["tokens"].items()})
print("heat",{k:v["score"] for k,v in d["heat"].items()})
print("ethbeat",{k:(v["total"],v["d30"],v["bridges"][:1]) for k,v in d["ethbeat"].items()}, d["bridges"].get("eth_price"))
print("bridges", {k: v["eth"] for k, v in d["bridges"]["chains"].items()})
for a in d["alerts"][:12]:
    print("-", a["key"], "|", a["text"][:110])
