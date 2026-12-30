"""Comeback watchlist.

Tokens on target chains whose all-time-high market cap reached >= min_ath_mc.
Discovery: CoinGecko category lists (free public API, gives ATH and ATH date).
Enrichment: GeckoTerminal tokens/multi (pool age, liquidity, 24h buyers/sellers)
and a rotating /tokens/{addr}/info call for holder counts (history kept in state).

Age rule: chains in cfg["max_age_days"] (Solana, Robinhood) keep only tokens whose
first pool is younger than that; other chains keep any age.

The watchlist is sticky: once a token qualifies it stays in state and is refreshed
via GeckoTerminal even if it drops out of the CoinGecko lists.
"""
import time, datetime as dt

BAD = ("usd", "eur", "stable", "xstock", "tokenized", "wrapped", "bridged", "staked",
       "restaked", "ondo", "robinhood token", " etf", "treasury", "fund", "gold", "silver")
BAD_SYMS = {"strk", "usn", "weth", "eth", "kbtc", "btc", "sol", "wsol"}


def _bad(sym, name):
    s = f"{sym} {name}".lower()
    return sym.lower() in BAD_SYMS or any(b in s for b in BAD)


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _age_days(iso):
    if not iso:
        return None
    try:
        t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    return round((_now() - t).total_seconds() / 86400, 1)


def discover(fetch, cfg, log):
    """CoinGecko category pages -> {chain: [coin rows]}"""
    out = {}
    for chain, spec in cfg["chains"].items():
        rows = {}
        for cat in spec["categories"]:
            for pg in range(1, spec.get("pages", 1) + 1):
                j = fetch("https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd"
                          f"&category={cat}&order=market_cap_desc&per_page=250&page={pg}"
                          "&price_change_percentage=24h,7d,30d&sparkline=true")
                time.sleep(cfg.get("cg_sleep", 7))
                if not isinstance(j, list) or not j:
                    break
                for c in j:
                    rows[c["id"]] = c
                if len(j) < 250:
                    break
        out[chain] = list(rows.values())
        log(f"  comeback: {chain} {len(rows)} coins from CoinGecko")
    return out


def _platforms(fetch, ids):
    j = fetch("https://api.coingecko.com/api/v3/coins/list?include_platform=true")
    if not isinstance(j, list):
        return {}
    ids = set(ids)
    return {c["id"]: c.get("platforms") or {} for c in j if c["id"] in ids}


def _gt_multi(fetch, net, addrs, sleep):
    res = {}
    for i in range(0, len(addrs), 30):
        j = fetch(f"https://api.geckoterminal.com/api/v2/networks/{net}/tokens/multi/"
                  f"{','.join(addrs[i:i + 30])}?include=top_pools")
        time.sleep(sleep)
        if not j or not j.get("data"):
            continue
        pools = {p["id"]: p.get("attributes", {}) for p in j.get("included", [])}
        for t in j["data"]:
            a = t["attributes"]
            tp = [pools[x["id"]] for x in (t.get("relationships", {}).get("top_pools", {}).get("data") or []) if x["id"] in pools]
            created = sorted([p["pool_created_at"] for p in tp if p.get("pool_created_at")])
            best = max(tp, key=lambda p: float(p.get("reserve_in_usd") or 0), default={})
            tx = (best.get("transactions") or {}).get("h24") or {}
            res[a["address"].lower()] = {
                "created": created[0] if created else None,
                "liq": round(float(a.get("total_reserve_in_usd") or 0)),
                "v24": round(float((a.get("volume_usd") or {}).get("h24") or 0)),
                "fdv": round(float(a.get("fdv_usd") or 0)),
                "gmc": round(float(a.get("market_cap_usd") or 0)),
                "price": float(a.get("price_usd") or 0),
                "pool": best.get("address"),
                "buyers24": tx.get("buyers"), "sellers24": tx.get("sellers"),
                "sym": a.get("symbol"), "name": a.get("name"), "img": a.get("image_url"),
            }
    return res


def _holders(fetch, net, addr, sleep):
    j = fetch(f"https://api.geckoterminal.com/api/v2/networks/{net}/tokens/{addr}/info")
    time.sleep(sleep)
    try:
        h = j["data"]["attributes"].get("holders") or {}
        return h.get("count"), (h.get("distribution_percentage") or {}).get("top_10")
    except (TypeError, KeyError):
        return None, None


def _thin(p, n=42):
    if not p:
        return []
    st = max(1, len(p) // n)
    return [float(f"{v:.4g}") for v in p[::st]]


def _ohlcv_ath(fetch, net, pool, sleep):
    """ATH/ATL from daily candles for tokens CoinGecko does not list."""
    j = fetch(f"https://api.geckoterminal.com/api/v2/networks/{net}/pools/{pool}/ohlcv/day?limit=400&currency=usd&token=base")
    time.sleep(sleep)
    try:
        rows = sorted(j["data"]["attributes"]["ohlcv_list"], key=lambda r: r[0])
    except (TypeError, KeyError):
        return None
    if not rows:
        return None
    hi = max(rows, key=lambda r: r[2])
    lo = min((r for r in rows if r[3] > 0), key=lambda r: r[3], default=rows[0])
    cl = [r[4] for r in rows]
    ch = lambda n: round((cl[-1] / cl[-1 - n] - 1) * 100) if len(cl) > n and cl[-1 - n] else None
    day = lambda ts: dt.datetime.fromtimestamp(ts, dt.timezone.utc).date().isoformat()
    return {"ath": hi[2], "athd": day(hi[0]), "atl": lo[3], "atld": day(lo[0]),
            "c7": ch(7), "c30": ch(30), "spark": [float(f"{v:.4g}") for v in cl[-30:]]}


def score(t):
    """0-100 'is it still alive' score. Higher = better comeback candidate."""
    mc = t.get("mc") or 0
    pts = 0.0
    turn = (t.get("v24") or 0) / mc if mc else 0          # daily turnover vs cap
    pts += min(turn / 0.3, 1) * 25
    pts += min((t.get("buyers24") or 0) / 300, 1) * 20
    liq = t.get("liq") or 0
    pts += min(liq / 150_000, 1) * 15
    c7 = t.get("c7")
    if c7 is not None:
        pts += max(min(c7 / 60, 1), -0.5) * 20
    hg = t.get("holders_chg7")
    if hg is not None:
        pts += max(min(hg / 10, 1), -0.5) * 20
    elif t.get("holders"):
        pts += 5
    return max(0, min(100, round(pts)))


def flags(t):
    f = []
    dd = t.get("dd")
    if t.get("c7") is not None and t["c7"] >= 50 and dd is not None and dd <= -50:
        f.append("разворот")
    if (t.get("v24") or 0) >= 0.3 * (t.get("mc") or 1e18):
        f.append("объём")
    if t.get("athd") and _age_days(t["athd"] + "T00:00:00Z") is not None and _age_days(t["athd"] + "T00:00:00Z") <= 3:
        f.append("новый ATH")
    if (t.get("liq") or 0) < 10_000:
        f.append("мало ликвидности")
    if t.get("holders_chg7") is not None and t["holders_chg7"] < -5:
        f.append("холдеры уходят")
    return f


def comeback_layer(state, fetch, cfg, log, run_discovery=True, deadline=None):
    """Returns {"asof", "items": [...], "rules": {...}}; mutates state['cb_watch'].
    deadline: unix time; slow enrichment steps are skipped once it passes (resume next run)."""
    late = lambda: deadline is not None and time.time() > deadline
    W = state.setdefault("cb_watch", {})          # key chain:addr -> stored row
    HH = state.setdefault("cb_holders", {})       # key -> [[date, count], ...]
    gt_sleep = cfg.get("gt_sleep", 6.5)
    min_mc = cfg["min_ath_mc"]

    if run_discovery:
        found = discover(fetch, cfg, log)
        need = [c["id"] for rows in found.values() for c in rows
                if not any(w.get("cg") == c["id"] for w in W.values())]
        plats = _platforms(fetch, need) if need else {}
        for chain, rows in found.items():
            spec = cfg["chains"][chain]
            for c in rows:
                if _bad(c.get("symbol", ""), c.get("name", "")):
                    continue
                p = c.get("current_price") or 0
                mc = c.get("market_cap") or c.get("fully_diluted_valuation") or 0
                athmc = mc * (c.get("ath") or 0) / p if p else 0
                if athmc < min_mc or athmc > 5e10:
                    continue
                key = next((k for k, w in W.items() if w.get("cg") == c["id"] and w["chain"] == chain), None)
                if key is None:
                    pl = plats.get(c["id"], {})
                    if len(pl) > spec.get("max_platforms", 3):
                        continue                    # multi-chain blue chip, not a local token
                    addr = next((v for k, v in pl.items() if spec["platform"] in k.lower() and v), None)
                    if not addr:
                        continue
                    key = f"{chain}:{addr.lower()}"
                    W[key] = {"chain": chain, "cg": c["id"], "addr": addr, "first_listed": _now().date().isoformat()}
                w = W[key]
                rd = lambda x: None if x is None else round(x)
                w.update({
                    "sym": (c.get("symbol") or "").upper(), "name": c.get("name"), "img": c.get("image"),
                    "price": p, "mc": round(mc), "athmc": round(athmc), "ath": c.get("ath"),
                    "athd": (c.get("ath_date") or "")[:10], "dd": rd(c.get("ath_change_percentage")),
                    "atl": c.get("atl"), "atld": (c.get("atl_date") or "")[:10],
                    "cg_v24": rd(c.get("total_volume")),
                    "c24": rd(c.get("price_change_percentage_24h_in_currency")),
                    "c7": rd(c.get("price_change_percentage_7d_in_currency")),
                    "c30": rd(c.get("price_change_percentage_30d_in_currency")),
                    "cg_asof": _now().isoformat(timespec="seconds"),
                    "spark": _thin((c.get("sparkline_in_7d") or {}).get("price") or []),
                })

    # seeds: tokens found elsewhere (Defined, manual) that CoinGecko does not list
    for chain, addrs in (cfg.get("seeds") or {}).items():
        for a in addrs:
            W.setdefault(f"{chain}:{a.lower()}", {"chain": chain, "cg": None, "addr": a,
                                                   "first_listed": _now().date().isoformat()})

    # GeckoTerminal enrichment for every watched token
    today_s = _now().date().isoformat()
    by_chain = {}
    for k, w in W.items():
        by_chain.setdefault(w["chain"], []).append(w)
    for chain, ws in by_chain.items():
        if late():
            log(f"  comeback: time budget reached, GT {chain} skipped this run")
            continue
        net = cfg["chains"][chain]["gt"]
        g = _gt_multi(fetch, net, [w["addr"] for w in ws], gt_sleep)
        for w in ws:
            x = g.get(w["addr"].lower())
            if not x:
                continue
            w.update({k: x[k] for k in ("created", "liq", "v24", "pool", "buyers24", "sellers24")})
            for f in ("sym", "name", "img"):
                if not w.get(f) and x.get(f) and x[f] != "missing.png":
                    w[f] = x[f].upper() if f == "sym" else x[f]
            if not w.get("cg") and x["price"] and x["pool"] and (w.get("ohlcv_day") != today_s) and not late():
                o = _ohlcv_ath(fetch, net, x["pool"], gt_sleep)
                if o:
                    w.update(o)
                    w["ohlcv_day"] = today_s
                    w["price"] = x["price"]
                    w["mc"] = x["gmc"] or x["fdv"]
                    w["athmc"] = round(w["mc"] * o["ath"] / x["price"]) if x["price"] else 0
                    w["dd"] = round((x["price"] / o["ath"] - 1) * 100) if o["ath"] else None
                continue
            if x["price"] and w.get("ath"):
                # live GT price beats the cached CoinGecko price between discovery runs
                ratio = x["price"] / w["price"] if w.get("price") else 1
                w["price"] = x["price"]
                w["mc"] = round((w.get("mc") or 0) * ratio) or x["gmc"] or x["fdv"]
                w["dd"] = round((x["price"] / w["ath"] - 1) * 100)
                if x["price"] > w["ath"]:
                    w["ath"], w["athd"], w["athmc"], w["dd"] = x["price"], _now().date().isoformat(), w["mc"], 0
        log(f"  comeback: GT {chain} {len(g)}/{len(ws)}")

    # holders: rotate the oldest-checked tokens
    today = _now().date().isoformat()
    order = sorted(W.items(), key=lambda kv: kv[1].get("holders_asof") or "")
    for k, w in order[: cfg.get("holders_per_run", 12)]:
        if late():
            break
        cnt, top10 = _holders(fetch, cfg["chains"][w["chain"]]["gt"], w["addr"], gt_sleep)
        w["holders_asof"] = _now().isoformat(timespec="seconds")
        if cnt:
            w["holders"], w["top10"] = cnt, top10
            hist = HH.setdefault(k, [])
            if hist and hist[-1][0] == today:
                hist[-1][1] = cnt
            else:
                hist.append([today, cnt])
            del hist[:-60]

    items = []
    for k, w in W.items():
        if not w.get("athmc") or w["athmc"] < min_mc or not w.get("price"):
            continue
        spec = cfg["chains"][w["chain"]]
        age = _age_days(w.get("created"))
        w["age_d"] = age
        if spec.get("max_age_days") and (age is None or age > spec["max_age_days"]):
            continue
        hist = HH.get(k) or []
        w["holders_chg7"] = None
        if len(hist) >= 2:
            old = next((c for d, c in hist if (_now().date() - dt.date.fromisoformat(d)).days >= 7), hist[0][1])
            if old:
                w["holders_chg7"] = round((hist[-1][1] / old - 1) * 100, 1)
        row = dict(w, key=k, hist=hist[-30:])
        row["x_from_atl"] = round(w["price"] / w["atl"], 1) if w.get("atl") else None
        row["score"] = score(row)
        row["flags"] = flags(row)
        items.append(row)
    items.sort(key=lambda r: -r["score"])
    return {"asof": _now().isoformat(timespec="seconds"), "items": items,
            "rules": {"min_ath_mc": min_mc,
                      "max_age_days": {c: s.get("max_age_days") for c, s in cfg["chains"].items()}}}
