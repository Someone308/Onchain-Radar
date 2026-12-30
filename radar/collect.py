"""Onchain radar collector.

Pulls free public data (DefiLlama, GeckoTerminal, Ethereum RPC), writes
docs/data/latest.json for the dashboard and data/state.json for history,
then runs alert rules (radar/alerts.py).

Stdlib only, so GitHub Actions needs no pip install.
"""
import json, os, re, sys, time, datetime as dt
import urllib.request, urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
STATE_PATH = os.path.join(ROOT, "data", "state.json")
OUT_PATH = os.path.join(ROOT, "docs", "data", "latest.json")
UA = {"User-Agent": "onchain-radar/1.0", "Accept": "application/json"}


# ---------------- http ----------------
def _http(url, body=None, retries=3, wait429=20):
    data = json.dumps(body).encode() if body is not None else None
    headers = dict(UA)
    if data is not None:
        headers["Content-Type"] = "application/json"
    for i in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=headers)
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 429 and i < retries - 1:
                time.sleep(wait429)
                continue
            if e.code in (500, 502, 503, 504) and i < retries - 1:
                time.sleep(3)
                continue
            log(f"HTTP {e.code} {url[:120]}")
            return None
        except Exception as e:  # network, json
            if i < retries - 1:
                time.sleep(3)
                continue
            log(f"ERR {type(e).__name__} {url[:120]}")
            return None


FETCH = _http  # tests replace this


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def pct(a, b):
    if a is None or not b:
        return None
    return round((a / b - 1) * 100, 1)


def r2(x, nd=2):
    return None if x is None else round(x, nd)


# ---------------- DefiLlama ----------------
def llama_chains(state):
    chains = FETCH("https://api.llama.fi/v2/chains") or []
    st = FETCH("https://stablecoins.llama.fi/stablecoins?includePrices=false") or {}
    S = {}

    def sv(o):
        return sum(float(v or 0) for v in (o or {}).values()) if isinstance(o, dict) else 0.0

    for a in st.get("peggedAssets", []):
        for c, v in (a.get("chainCirculating") or {}).items():
            s = S.setdefault(c, {"now": 0, "d1": 0, "d7": 0, "d30": 0})
            s["now"] += sv(v.get("current"))
            s["d1"] += sv(v.get("circulatingPrevDay"))
            s["d7"] += sv(v.get("circulatingPrevWeek"))
            s["d30"] += sv(v.get("circulatingPrevMonth"))

    targets = CFG["targets"]
    sel = [c for c in chains if (c.get("tvl") or 0) >= CFG["chain_min_tvl_musd"] * 1e6 or c["name"] in targets]
    sel.sort(key=lambda c: -(c.get("tvl") or 0))

    ids = sorted({"coingecko:" + c["gecko_id"] for c in sel if c.get("gecko_id")} | {"coingecko:ethereum"})
    px = {}
    for period in ("7d", "30d"):
        j = FETCH("https://coins.llama.fi/percentage/" + ",".join(ids) + "?period=" + period) or {}
        px[period] = j.get("coins", {})

    today = int(now_utc().timestamp()) // 86400 * 86400
    rows = []
    for c in sel:
        name = c["name"]
        enc = urllib.request.quote(name)
        h = FETCH("https://api.llama.fi/v2/historicalChainTvl/" + enc) or []
        d = FETCH("https://api.llama.fi/overview/dexs/" + enc + "?excludeTotalDataChartBreakdown=true") or {}
        time.sleep(0.15)
        tv = {}
        if h:
            L = len(h)
            tv = {"now": h[-1]["tvl"], "d7": h[max(0, L - 8)]["tvl"], "d30": h[max(0, L - 31)]["tvl"],
                  "first": next((x["date"] for x in h if x["tvl"] > 0), None),
                  "ser": [round(x["tvl"] / 1e6, 1) for x in h[-30:]]}
        dx = {}
        tc = [x for x in (d.get("totalDataChart") or []) if x[0] < today]
        if tc:
            s = [x[1] for x in tc]
            L = len(s)
            w = lambda a, b: sum(s[max(0, L - b):L - a])
            dx = {"v7": w(0, 7), "vp7": w(7, 14), "v30": w(0, 30), "vp30": w(30, 60),
                  "ser": [round(v / 1e6, 2) for v in s[-30:]]}
        gid = "coingecko:" + (c.get("gecko_id") or "ethereum")
        stc = S.get(name)
        M = lambda x: None if x is None else round(x / 1e6, 2)
        rows.append({
            "n": name, "sym": c.get("tokenSymbol") if c.get("gecko_id") else None,
            "tvl": M(tv.get("now")), "t7": pct(tv.get("now"), tv.get("d7")), "t30": pct(tv.get("now"), tv.get("d30")),
            "st": M(stc["now"]) if stc else None,
            "s1": M(stc["now"] - stc["d1"]) if stc else None,
            "s7": M(stc["now"] - stc["d7"]) if stc else None,
            "s30": M(stc["now"] - stc["d30"]) if stc else None,
            "v7": M(dx.get("v7")), "v7c": pct(dx.get("v7"), dx.get("vp7")), "v30c": pct(dx.get("v30"), dx.get("vp30")),
            "px7": r2(px["7d"].get(gid), 1), "px30": r2(px["30d"].get(gid), 1),
            "born": dt.datetime.utcfromtimestamp(tv["first"]).strftime("%Y-%m") if tv.get("first") else None,
            "sp": tv.get("ser") if name in targets else None,
            "dp": dx.get("ser") if name in targets else None,
        })
    return rows


def llama_launchpads(state):
    ov = FETCH("https://api.llama.fi/overview/fees?excludeTotalDataChart=true&excludeTotalDataChartBreakdown=true") or {}
    lps = [p for p in ov.get("protocols", []) if p.get("category") == "Launchpad"
           and (p.get("total30d") or 0) >= CFG["launchpad_min_fees30d"]]
    out = []
    peaks = state.setdefault("lp_peak", {})
    for p in lps:
        j = FETCH("https://api.llama.fi/summary/fees/" + p["slug"] + "?dataType=dailyFees") or {}
        time.sleep(0.15)
        tc = j.get("totalDataChart") or []
        first = next((x[0] for x in tc if x[1] > 0), None)
        by = {}
        for ts, o in (j.get("totalDataChartBreakdown") or [])[-7:]:
            for ch, v in (o or {}).items():
                val = sum(float(x or 0) for x in v.values()) if isinstance(v, dict) else float(v or 0)
                by[ch] = by.get(ch, 0) + val
        peak = max([x[1] for x in tc] or [0])
        peaks[p["slug"]] = max(peaks.get(p["slug"], 0), peak)
        out.append({
            "n": p["name"], "slug": p["slug"], "u": j.get("url") or "",
            "f1": round(p.get("total24h") or 0), "f7": round(p.get("total7d") or 0), "f30": round(p.get("total30d") or 0),
            "c7": None if p.get("change_7dover7d") is None else round(p["change_7dover7d"]),
            "first": dt.datetime.utcfromtimestamp(first).strftime("%Y-%m-%d") if first else None,
            "bc": sorted([[k, round(v)] for k, v in by.items() if v >= 1], key=lambda x: -x[1])[:4],
            "s": [round(x[1]) for x in tc[-21:]],
            "peak": round(peaks[p["slug"]]),
        })
    out.sort(key=lambda x: -x["f7"])
    return out


# ---------------- GeckoTerminal ----------------
def gecko_layer(state):
    g = CFG["gecko"]
    rx = re.compile(g["launchpad_name_regex"], re.I)
    seen = state.setdefault("gt_dex_seen", {})
    t_now = now_utc()
    res = {}
    for chain, net in CFG["gecko_networks"].items():
        pools = {}
        for kind, pages, path in (("new", g["new_pool_pages"], f"/networks/{net}/new_pools?page={{p}}"),
                                  ("top", g["top_pool_pages"], f"/networks/{net}/pools?page={{p}}&sort=h24_volume_usd_desc")):
            for pg in range(1, pages + 1):
                j = FETCH("https://api.geckoterminal.com/api/v2" + path.format(p=pg))
                time.sleep(g["sleep_sec"])
                if not j or not j.get("data"):
                    break
                for d in j["data"]:
                    a = d.get("attributes", {})
                    tx = (a.get("transactions") or {}).get("h24") or {}
                    vol = a.get("volume_usd") or {}
                    pid = a.get("address")
                    created = a.get("pool_created_at")
                    age_h = None
                    if created:
                        try:
                            age_h = (t_now - dt.datetime.fromisoformat(created.replace("Z", "+00:00"))).total_seconds() / 3600
                        except ValueError:
                            pass
                    pools[pid] = {
                        "dex": d["relationships"]["dex"]["data"]["id"], "name": a.get("name"),
                        "liq": float(a.get("reserve_in_usd") or 0), "v24": float(vol.get("h24") or 0),
                        "buyers": int(tx.get("buyers") or 0), "buys": int(tx.get("buys") or 0), "sells": int(tx.get("sells") or 0),
                        "mc": float(a.get("market_cap_usd") or a.get("fdv_usd") or 0),
                        "ch24": float((a.get("price_change_percentage") or {}).get("h24") or 0),
                        "age_h": None if age_h is None else round(age_h, 1), "addr": pid,
                    }
        dexes = {}
        for p in pools.values():
            x = dexes.setdefault(p["dex"], {"dex": p["dex"], "pools": 0, "liquid": 0, "new24": 0, "new24_liquid": 0,
                                           "v24": 0.0, "buyers": 0, "top": []})
            liquid = p["liq"] >= g["liquid_pool_min_usd"] and p["buyers"] >= g["liquid_pool_min_buyers24"]
            x["pools"] += 1
            x["liquid"] += liquid
            x["v24"] += p["v24"]
            x["buyers"] += p["buyers"]
            if p["age_h"] is not None and p["age_h"] <= 24:
                x["new24"] += 1
                x["new24_liquid"] += liquid
            if liquid:
                x["top"].append(p)
        baseline_run = chain not in seen
        key_seen = seen.setdefault(chain, {})
        base = state.setdefault("gt_baseline", {}).setdefault(chain, [])
        lst = []
        for x in dexes.values():
            x["top"] = sorted(x["top"], key=lambda p: -p["v24"])[:5]
            x["launchpad_like"] = bool(rx.search(x["dex"]))
            first = key_seen.get(x["dex"])
            if not first:
                key_seen[x["dex"]] = first = t_now.strftime("%Y-%m-%d")
                if baseline_run:
                    base.append(x["dex"])
            x["first_seen"] = first
            x["baseline"] = x["dex"] in base
            x["v24"] = round(x["v24"])
            lst.append(x)
        lst.sort(key=lambda x: (-x["liquid"], -x["v24"]))
        res[chain] = {"network": net, "pools_scanned": len(pools), "dexes": lst}
    return res


# ---------------- Bridges (Ethereum RPC) ----------------
def _rpc(method, params):
    for url in CFG["bridges"]["eth_rpcs"]:
        j = FETCH(url, body={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, retries=2)
        if j and "result" in j:
            return j["result"]
    return None


def _bal(addr):
    r = _rpc("eth_getBalance", [addr, "latest"])
    return int(r, 16) / 1e18 if r else None


def _erc20(token, holder, dec):
    data = "0x70a08231" + holder.lower().replace("0x", "").rjust(64, "0")
    r = _rpc("eth_call", [{"to": token, "data": data}, "latest"])
    return int(r, 16) / 10 ** dec if r and r != "0x" else None


def bridges_layer(state):
    b = CFG["bridges"]
    out, lockboxes = {}, {}
    for chain, c in b["chains"].items():
        lb = _rpc("eth_call", [{"to": c["portal"], "data": "0xb682c444"}, "latest"])  # ethLockbox()
        lock = None
        if lb and len(lb) >= 66 and int(lb, 16) != 0:
            lock = "0x" + lb[-40:]
        holder = lock or c["portal"]
        eth = _bal(holder)
        toks = {s: _erc20(t["address"], c["std_bridge"], t["decimals"]) for s, t in b["l1_tokens"].items()}
        lockboxes.setdefault(holder.lower(), []).append(chain)
        out[chain] = {"eth": None if eth is None else round(eth, 2), "eth_holder": holder, "lockbox": bool(lock),
                      "tokens": {k: None if v is None else round(v, 2) for k, v in toks.items()}}
    for chain, o in out.items():
        sharers = lockboxes.get(o["eth_holder"].lower(), [])
        o["shared_with"] = [s for s in sharers if s != chain]
    # daily history in state, so deltas appear without an archive node
    day = now_utc().strftime("%Y-%m-%d")
    hist = state.setdefault("bridge_hist", {})
    hist[day] = {k: {"eth": v["eth"], **{t: v["tokens"].get(t) for t in b["l1_tokens"]}} for k, v in out.items()}
    for d in sorted(hist)[:-120]:
        del hist[d]
    days = sorted(hist)

    def ago(n):
        target = (now_utc() - dt.timedelta(days=n)).strftime("%Y-%m-%d")
        older = [d for d in days if d <= target]
        return hist[older[-1]] if older else None

    for chain, o in out.items():
        for n in (1, 7, 30):
            h = ago(n)
            prev = h.get(chain, {}).get("eth") if h else None
            o[f"eth_d{n}"] = None if prev is None or o["eth"] is None else round(o["eth"] - prev, 2)
    return {"chains": out, "history_days": len(days), "source": b["source"]}


# ---------------- Token leaders (GeckoTerminal OHLCV) ----------------
BASE_SYMS = re.compile(r"^(W?ETH|USDC(\.e)?|USDT0?|USD₮0|USDG|USDe|sUSDe|DAI|GHO|frxUSD|W?BTC|kBTC|cbBTC|wstETH|weETH|W?SOL|USD1|PYUSD|W?HYPE|STRK|kHYPE|stHYPE)$", re.I)


def _ohlcv(net, pool):
    j = FETCH(f"https://api.geckoterminal.com/api/v2/networks/{net}/pools/{pool}/ohlcv/day?limit=31&currency=usd")
    time.sleep(CFG["tokens"]["sleep_sec"])
    try:
        rows = sorted(j["data"]["attributes"]["ohlcv_list"], key=lambda x: x[0])
    except (TypeError, KeyError):
        return None
    return [[int(r[0]), float(r[4]), float(r[5])] for r in rows]


def _chg(closes, n):
    if len(closes) <= n or not closes[-1 - n]:
        return None
    return round((closes[-1] / closes[-1 - n] - 1) * 100, 1)


def tokens_layer(state):
    t = CFG["tokens"]
    first_seen = state.setdefault("tok_first_seen", {})
    out = {}
    for chain, net in CFG["gecko_networks"].items():
        best = {}
        for sort in ("h24_volume_usd_desc", "h24_tx_count_desc"):
            for pg in range(1, t["pages"] + 1):
                j = FETCH(f"https://api.geckoterminal.com/api/v2/networks/{net}/pools?page={pg}&sort={sort}&include=base_token")
                time.sleep(CFG["tokens"]["sleep_sec"])
                if not j or not j.get("data"):
                    break
                inc = {x["id"]: x.get("attributes", {}) for x in j.get("included", [])}
                for d in j["data"]:
                    a = d["attributes"]
                    bid = d["relationships"]["base_token"]["data"]["id"]
                    sym = inc.get(bid, {}).get("symbol") or (a.get("name") or "?").split(" /")[0]
                    if BASE_SYMS.match(sym or ""):
                        continue
                    liq = float(a.get("reserve_in_usd") or 0)
                    if liq < t["min_liq"]:
                        continue
                    tx = (a.get("transactions") or {}).get("h24") or {}
                    rec = {"sym": sym, "name": inc.get(bid, {}).get("name"), "token": bid.split("_", 1)[-1],
                           "pool": a["address"], "dex": d["relationships"]["dex"]["data"]["id"],
                           "liq": round(liq), "mc": round(float(a.get("market_cap_usd") or a.get("fdv_usd") or 0)),
                           "v24": round(float((a.get("volume_usd") or {}).get("h24") or 0)),
                           "ch24": float((a.get("price_change_percentage") or {}).get("h24") or 0),
                           "buyers": int(tx.get("buyers") or 0), "sellers": int(tx.get("sellers") or 0),
                           "created": (a.get("pool_created_at") or "")[:10]}
                    k = rec["token"]
                    if k not in best or rec["liq"] > best[k]["liq"]:
                        best[k] = rec
        toks = sorted(best.values(), key=lambda r: -r["v24"])[: t["ohlcv_top"]]
        fs = first_seen.setdefault(chain, {})
        day = now_utc().strftime("%Y-%m-%d")
        series = {}
        for r in toks:
            o = _ohlcv(net, r["pool"])
            if not o:
                continue
            closes = [x[1] for x in o]
            vols = [x[2] for x in o]
            series[r["token"]] = o
            r["ch7"], r["ch14"], r["ch30"] = _chg(closes, 7), _chg(closes, 14), _chg(closes, 30)
            lo14 = min(closes[-15:]) if len(closes) >= 2 else None
            r["x_low14"] = round(closes[-1] / lo14, 2) if lo14 else None
            v7, vp7 = sum(vols[-7:]), sum(vols[-14:-7])
            r["v7"] = round(v7)
            r["vtrend"] = round((v7 / vp7 - 1) * 100) if vp7 else None
            r["spark"] = [round(c, 10) for c in closes[-30:]]
            r["first_seen"] = fs.setdefault(r["token"], day)
        # breadth timeline: per day, tokens up >= x over trailing 7d (liquid only)
        lead = [r for r in toks if r.get("spark") and r["liq"] >= t["breadth_min_liq"]]
        timeline = []
        days = sorted({x[0] for o in series.values() for x in o})[-24:]
        for dts in days:
            n = 0
            for r in lead:
                o = {x[0]: x[1] for x in series[r["token"]]}
                prev = o.get(dts - 7 * 86400)
                if prev and o.get(dts) and o[dts] / prev >= t["breadth_mult"]:
                    n += 1
            timeline.append([dt.datetime.utcfromtimestamp(dts).strftime("%m-%d"), n])
        out[chain] = {"network": net, "tokens": toks, "breadth": timeline,
                      "winners14": sum(1 for r in lead if (r.get("ch14") or 0) >= 100)}
    return out


def heat_scores(out):
    """0-100 per target chain: clean inflow, breadth of winners, momentum, activity, buyers.
    Parts without data are left out and the rest is rescaled."""
    chains = {c["n"]: c for c in out.get("chains") or []}
    res = {}
    clamp = lambda x: max(0.0, min(1.0, x))
    W = {"inflow": 25, "breadth": 30, "momentum": 15, "activity": 15, "buyers": 15}
    for chain in CFG["targets"]:
        c = chains.get(chain, {})
        tk = (out.get("tokens") or {}).get(chain)
        parts, reasons = {}, []
        if c.get("st") and c.get("s30") is not None:
            base = max(c["st"] - c["s30"], 1)
            inflow_pct = c["s30"] / base * 100
            parts["inflow"] = clamp(inflow_pct / 30) * clamp(c["s30"] / 50)  # needs +$50M to count fully
            reasons.append(f"стейблы {c['s30']:+.1f}M за 30д ({inflow_pct:+.0f}%)")
        if c.get("v30c") is not None:
            parts["activity"] = clamp(c["v30c"] / 100)
            reasons.append(f"DEX 30д {c['v30c']:+.0f}% к пред.")
        if tk and tk.get("tokens"):
            toks = tk["tokens"]
            win = tk.get("winners14", 0)
            c7 = sorted(r["ch7"] for r in toks if r.get("ch7") is not None)
            med7 = c7[len(c7) // 2] if c7 else 0
            buyers = sum(r.get("buyers") or 0 for r in toks)
            parts.update({"breadth": clamp(win / 5), "momentum": clamp(med7 / 50), "buyers": clamp(buyers / 3000)})
            reasons.insert(1, f"{win} токенов x2+ за 14д")
            reasons.append(f"медиана 7д по лидерам {med7:+.0f}%")
            reasons.append(f"{buyers:,} покупателей за 24ч в топ-токенах".replace(",", " "))
        else:
            reasons.append("нет данных по токенам")
        wsum = sum(W[k] for k in parts) or 1
        score = round(sum(parts[k] * W[k] for k in parts) / wsum * 100)
        res[chain] = {"score": score, "parts": {k: round(parts.get(k, 0), 2) for k in W}, "reasons": reasons,
                      "partial": len(parts) < len(W)}
    return res

# ---------------- All bridges per chain (ETHBEAT, ex-L2BEAT) ----------------
def ethbeat_layer(state):
    out = {}
    for chain, pid in CFG["ethbeat"]["projects"].items():
        toks = FETCH(f"https://api.ethbeat.org/v1/project/{pid}/tokens") or []
        chart = FETCH(f"https://api.ethbeat.org/v1/tvs/{pid}?range=30d") or []
        time.sleep(1)
        if not isinstance(chart, list) or not chart:
            continue
        chart = sorted(chart, key=lambda p: p["timestamp"])
        last = chart[-1]

        def at(days):
            ts = last["timestamp"] - days * 86400
            older = [p for p in chart if p["timestamp"] <= ts]
            return older[-1] if older else None

        def d(a, b, f):
            try:
                return round(f(a) - f(b)) if a and b else None
            except (KeyError, TypeError):
                return None
        p7, p30 = at(7), chart[0]
        by_bridge = {}
        for x in toks if isinstance(toks, list) else []:
            names = " + ".join(b.get("name", "?") for b in ((x.get("bridgedUsing") or {}).get("bridges") or []))
            if not names:
                names = {"native": "выпущен в сети", "canonical": "канонический мост"}.get(x.get("source"), "другое")
            by_bridge[names] = by_bridge.get(names, 0) + float(x.get("valueUsd") or 0)
        top = sorted(toks if isinstance(toks, list) else [], key=lambda x: -float(x.get("valueUsd") or 0))[:10]
        out[chain] = {
            "total": round(last["totalTvs"]), "eth_price": last.get("ethPrice"),
            "src": {k: round(v) for k, v in (last.get("bySource") or {}).items()},
            "cat": {k: round(v) for k, v in (last.get("byCategory") or {}).items()},
            "d7": d(last, p7, lambda p: p["totalTvs"]), "d30": d(last, p30, lambda p: p["totalTvs"]),
            "st7": d(last, p7, lambda p: p["byCategory"]["stablecoins"]), "st30": d(last, p30, lambda p: p["byCategory"]["stablecoins"]),
            "ext30": d(last, p30, lambda p: p["bySource"]["external"]), "can30": d(last, p30, lambda p: p["bySource"]["canonical"]),
            "ser": [round(p["totalTvs"] / 1e6, 1) for p in chart[::4] + [last]],
            "bridges": sorted([[k, round(v)] for k, v in by_bridge.items()], key=lambda x: -x[1])[:8],
            "top": [[x.get("symbol"), round(float(x.get("valueUsd") or 0)), x.get("source"),
                     " + ".join(b.get("name", "") for b in ((x.get("bridgedUsing") or {}).get("bridges") or []))] for x in top],
        }
    return out


def eth_price():
    j = FETCH("https://coins.llama.fi/prices/current/coingecko:ethereum") or {}
    return ((j.get("coins") or {}).get("coingecko:ethereum") or {}).get("price")


# ---------------- main ----------------
def load_state():
    try:
        return json.load(open(STATE_PATH, encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save(out, state):
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    json.dump(out, open(OUT_PATH, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    json.dump(state, open(STATE_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def main():
    t0 = time.time()
    state = load_state()
    prev = {}
    try:
        prev = json.load(open(OUT_PATH, encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    t = now_utc()
    last_heavy = state.get("last_heavy")
    heavy_due = (not last_heavy or not prev.get("chains")
                 or (t - dt.datetime.fromisoformat(last_heavy)).total_seconds() / 60 >= CFG["defillama_heavy_every_min"]
                 or os.environ.get("RADAR_FORCE_HEAVY") == "1")
    out = {"asof": t.isoformat(timespec="seconds"), "targets": CFG["targets"]}
    if heavy_due:
        log("DefiLlama: full refresh")
        out["chains"] = llama_chains(state)
        out["launchpads"] = llama_launchpads(state)
        out["llama_asof"] = out["asof"]
        state["last_heavy"] = t.isoformat()
    else:
        out["chains"], out["launchpads"], out["llama_asof"] = prev.get("chains"), prev.get("launchpads"), prev.get("llama_asof")
    log("GeckoTerminal layer")
    out["gecko"] = gecko_layer(state)
    log("Bridges via RPC")
    out["bridges"] = bridges_layer(state)
    out["bridges"]["eth_price"] = eth_price()
    log("All bridges (ETHBEAT)")
    out["ethbeat"] = ethbeat_layer(state)
    log("Token leaders")
    out["tokens"] = tokens_layer(state)
    out["heat"] = heat_scores(out)
    # checkpoint: if the runner is killed during the slow comeback layer, the
    # main radar data is already on disk and the workflow still commits it
    out["comeback"] = prev.get("comeback")
    save(out, state)
    log(f"checkpoint saved at {time.time() - t0:.0f}s")
    log("Comeback watchlist")
    from comeback import comeback_layer
    cb = CFG["comeback"]
    last_cb = state.get("last_cb_discovery")
    cb_due = (not last_cb or (t - dt.datetime.fromisoformat(last_cb)).total_seconds() / 60 >= cb["every_min"]
              or os.environ.get("RADAR_FORCE_HEAVY") == "1")
    try:
        out["comeback"] = comeback_layer(state, FETCH, cb, log, run_discovery=cb_due,
                                       deadline=t0 + float(os.environ.get("RADAR_BUDGET_MIN", "50")) * 60)
        if cb_due:
            state["last_cb_discovery"] = t.isoformat()
    except Exception as e:  # never let the watchlist break the main run
        log(f"comeback failed: {e!r}")
        out["comeback"] = prev.get("comeback")

    from alerts import run_alerts
    out["alerts"] = run_alerts(out, state, CFG)

    save(out, state)
    log(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main()
