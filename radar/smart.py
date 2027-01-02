"""Smart wallets layer: what the verified traders from data/wallets.txt are buying.

Source: Blockscout REST API v2 (free, no key) for Ink and Robinhood Chain.
A buy = ERC-20 transfer INTO the wallet inside a transaction the wallet itself
sent (swap on a DEX or a launchpad). Transfers the wallet did not initiate
(airdrops, payouts, someone sending tokens) are ignored. A sell = transfer OUT
of the wallet inside its own transaction.
"""
import datetime as dt, os, re, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CHAIN_CODES = {"R": "Robinhood Chain", "I": "Ink", "E": "Elysium"}
BASE = re.compile(r"^(W?ETH|USDC(\.e)?|USDT0?|USD₮0|USDG|USDe|sUSDe|DAI|GHO|frxUSD|W?BTC|kBTC|cbBTC|wstETH|weETH|USD1|PYUSD|W?HYPE|kHYPE|stHYPE|W?OKB)$", re.I)


UA = {"User-Agent": "onchain-radar/1.0 (+https://github.com/Someone308/Onchain-Radar)", "Accept": "application/json"}
STATS = {"ok": 0, "err": {}}


def _get(url):
    import json, urllib.request, urllib.error
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                STATS["ok"] += 1
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 429 and i < 2:
                time.sleep(5)
                continue
            STATS["err"][str(e.code)] = STATS["err"].get(str(e.code), 0) + 1
            return None
        except Exception as e:
            if i < 2:
                time.sleep(2)
                continue
            STATS["err"][type(e).__name__] = STATS["err"].get(type(e).__name__, 0) + 1
            return None


def pro_fetch(key, chain_ids):
    """Official Blockscout PRO API (free key from dev.blockscout.com), Etherscan-style
    account endpoints, reshaped into the REST v2 shape wallet_activity() reads."""
    def f(url):
        api, rest = url.split("/addresses/", 1)
        chain_id = chain_ids.get(api)
        if not chain_id:
            return _get(url)
        addr, tail = rest.split("/", 1)
        base = f"https://api.blockscout.com/v2/api?chainid={chain_id}&module=account&address={addr}&sort=desc&page=1&offset=100&apikey={key}"
        if tail.startswith("transactions"):
            j = _get(base + "&action=txlist")
            if not j or not isinstance(j.get("result"), list):
                return None if j is None else {"items": []}
            return {"items": [{"hash": t["hash"], "status": "ok" if t.get("isError") in ("0", 0, None) else "error",
                               "timestamp": dt.datetime.fromtimestamp(int(t["timeStamp"]), dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000Z")}
                              for t in j["result"] if (t.get("from") or "").lower() == addr.lower()]}
        j = _get(base + "&action=tokentx")
        if not j or not isinstance(j.get("result"), list):
            return None if j is None else {"items": []}
        return {"items": [{"transaction_hash": t["hash"],
                           "timestamp": dt.datetime.fromtimestamp(int(t["timeStamp"]), dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000Z"),
                           "token": {"symbol": t.get("tokenSymbol"), "name": t.get("tokenName"), "address_hash": t.get("contractAddress")},
                           "from": {"hash": t.get("from")}, "to": {"hash": t.get("to")}} for t in j["result"]]}
    return f


def load_wallets(path=None):
    path = path or os.path.join(ROOT, "data", "wallets.txt")
    out = []
    for line in open(path, encoding="utf-8"):
        p = line.split()
        if not p or p[0].startswith("#") or len(p) < 3:
            continue
        out.append({"q": "core" if p[0] == "C" else "good", "addr": "0x" + p[1].lower(),
                    "chains": [CHAIN_CODES[c] for c in p[2] if c in CHAIN_CODES],
                    "pnl_k": int(p[3]) if len(p) > 3 else None, "eff": int(p[4]) if len(p) > 4 else None})
    return out


def _ts(s):
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00").split(".")[0] + "+00:00")
    except Exception:
        return None


def wallet_activity(fetch, api, addr, since, sleep):
    """-> (buys, sells): lists of dicts {t, token, sym, name, tx}"""
    txs = fetch(f"{api}/addresses/{addr}/transactions?filter=from")
    time.sleep(sleep)
    if txs is None:
        return None
    txs = txs or {}
    items = txs.get("items") or []
    own = {t.get("hash") for t in items if t.get("status") in (None, "ok")}
    last_tx = max((t.get("timestamp") or "" for t in items), default="") or None
    tr = fetch(f"{api}/addresses/{addr}/token-transfers?type=ERC-20") or {}
    time.sleep(sleep)
    # swaps sent by a bot/relayer: the wallet both receives and pays inside one tx
    ins, outs = set(), set()
    for x in tr.get("items") or []:
        h = x.get("transaction_hash")
        if ((x.get("to") or {}).get("hash") or "").lower() == addr:
            ins.add(h)
        if ((x.get("from") or {}).get("hash") or "").lower() == addr:
            outs.add(h)
    swaps = ins & outs
    buys, sells = [], []
    for x in tr.get("items") or []:
        t = _ts(x.get("timestamp") or "")
        if not t or t < since:
            continue
        tok = x.get("token") or {}
        sym = tok.get("symbol") or "?"
        taddr = (tok.get("address_hash") or tok.get("address") or "").lower()
        if not taddr or BASE.match(sym):
            continue
        txh = x.get("transaction_hash") or x.get("tx_hash")
        if txh not in own and txh not in swaps:
            continue
        rec = {"t": t.isoformat(timespec="minutes"), "token": taddr, "sym": sym, "name": tok.get("name"), "tx": txh}
        to = ((x.get("to") or {}).get("hash") or "").lower()
        fr = ((x.get("from") or {}).get("hash") or "").lower()
        if to == addr:
            buys.append(rec)
        elif fr == addr:
            sells.append(rec)
    return buys, sells, last_tx


def gt_tokens(fetch, net, addrs, sleep):
    """GeckoTerminal tokens/multi with the best pool's dex -> {addr: info}"""
    res = {}
    for i in range(0, len(addrs), 30):
        j = fetch(f"https://api.geckoterminal.com/api/v2/networks/{net}/tokens/multi/"
                  f"{','.join(addrs[i:i + 30])}?include=top_pools")
        time.sleep(sleep)
        if not j or not j.get("data"):
            continue
        pools = {p["id"]: p for p in j.get("included", [])}
        for t in j["data"]:
            a = t["attributes"]
            tp = [pools[x["id"]] for x in (t.get("relationships", {}).get("top_pools", {}).get("data") or []) if x["id"] in pools]
            best = max(tp, key=lambda p: float(p["attributes"].get("reserve_in_usd") or 0), default=None)
            ba = best["attributes"] if best else {}
            tx = (ba.get("transactions") or {}).get("h24") or {}
            created = sorted(p["attributes"].get("pool_created_at") for p in tp if p["attributes"].get("pool_created_at"))
            res[a["address"].lower()] = {
                "price": float(a.get("price_usd") or 0),
                "mc": round(float(a.get("market_cap_usd") or a.get("fdv_usd") or 0)),
                "liq": round(float(a.get("total_reserve_in_usd") or 0)),
                "v24": round(float((a.get("volume_usd") or {}).get("h24") or 0)),
                "pool": ba.get("address"),
                "dex": ((best or {}).get("relationships", {}).get("dex", {}).get("data") or {}).get("id"),
                "ch24": float((ba.get("price_change_percentage") or {}).get("h24") or 0),
                "buyers24": tx.get("buyers"), "sellers24": tx.get("sellers"),
                "created": (created[0] or "")[:10] if created else None,
                "img": a.get("image_url") if a.get("image_url") not in (None, "missing.png") else None,
            }
    return res


def smart_layer(fetch, cfg, log, now=None, wallets=None, efetch=None):
    sc = cfg["smart"]
    key = os.environ.get("BLOCKSCOUT_API_KEY") or None
    if efetch is None:
        efetch = pro_fetch(key, {sc["explorers"][c]: i for c, i in sc["chain_ids"].items() if c in sc["explorers"]}) if key else _get
    now = now or dt.datetime.now(dt.timezone.utc)
    since = now - dt.timedelta(hours=sc["window_h"])
    fresh = now - dt.timedelta(hours=sc["fresh_h"])
    wallets = wallets if wallets is not None else load_wallets()
    agg, recent, checked, skipped, active7, failed = {}, [], 0, 0, 0, 0
    for w in wallets:
        for chain in w["chains"]:
            api = sc["explorers"].get(chain)
            if not api:
                skipped += 1
                continue
            try:
                res = wallet_activity(efetch, api, w["addr"], since, sc["sleep_sec"])
                if res is None:
                    failed += 1
                    continue
                buys, sells, last_tx = res
            except Exception as e:  # one bad wallet never breaks the layer
                log(f"  smart: {w['addr'][:10]} {chain} {e!r}")
                continue
            checked += 1
            if last_tx and last_tx >= (now - dt.timedelta(days=7)).isoformat()[:19]:
                active7 += 1
            for b in buys:
                a = agg.setdefault(f"{chain}:{b['token']}", {"chain": chain, "token": b["token"], "sym": b["sym"],
                                                            "name": b["name"], "buyers": {}, "sellers": {}, "n_buys": 0,
                                                            "first": b["t"], "last": b["t"]})
                a["buyers"].setdefault(w["addr"], w["q"])
                a["n_buys"] += 1
                a["first"], a["last"] = min(a["first"], b["t"]), max(a["last"], b["t"])
                recent.append(dict(b, chain=chain, wallet=w["addr"], q=w["q"], side="buy"))
            for s in sells:
                a = agg.get(f"{chain}:{s['token']}")
                if a is not None:
                    a["sellers"][w["addr"]] = max(a["sellers"].get(w["addr"], ""), s["t"])
                recent.append(dict(s, chain=chain, wallet=w["addr"], q=w["q"], side="sell"))
    toks = []
    for key, a in agg.items():
        core = sum(1 for q in a["buyers"].values() if q == "core")
        good = len(a["buyers"]) - core
        exited = [w for w, t in a["sellers"].items() if w in a["buyers"]]
        toks.append({"key": key, "chain": a["chain"], "token": a["token"], "sym": a["sym"], "name": a["name"],
                     "wallets": len(a["buyers"]), "core": core, "good": good, "n_buys": a["n_buys"],
                     "exited": len(exited), "holding": len(a["buyers"]) - len(exited),
                     "first": a["first"], "last": a["last"], "fresh": a["last"] >= fresh.isoformat(timespec="minutes"),
                     "weight": core * 2 + good, "who": sorted(a["buyers"])[:12]})
    toks.sort(key=lambda r: (-r["weight"], r["first"]))
    top = toks[: sc["enrich_top"]]
    by_chain = {}
    for r in top:
        by_chain.setdefault(r["chain"], []).append(r["token"])
    for chain, addrs in by_chain.items():
        info = gt_tokens(fetch, cfg["gecko_networks"][chain], addrs, sc["gt_sleep"])
        for r in top:
            if r["chain"] == chain and r["token"] in info:
                r.update(info[r["token"]])
    lp = {}
    for r in top:
        if r.get("dex"):
            d = lp.setdefault(f"{r['chain']}|{r['dex']}", {"chain": r["chain"], "dex": r["dex"], "tokens": 0, "wallets": set()})
            d["tokens"] += 1
            d["wallets"].update(r["who"])
    venues = sorted([{"chain": v["chain"], "dex": v["dex"], "tokens": v["tokens"], "wallets": len(v["wallets"])}
                     for v in lp.values()], key=lambda v: (-v["wallets"], -v["tokens"]))
    recent.sort(key=lambda r: r["t"], reverse=True)
    log(f"  smart: explorer ok {STATS['ok']}, errors {STATS['err']}")
    log(f"  smart: {failed} failed, {checked} wallet-chains checked, {len(toks)} tokens bought, {skipped} skipped (no explorer)")
    return {"asof": now.isoformat(timespec="seconds"), "window_h": sc["window_h"], "fresh_h": sc["fresh_h"],
            "wallets_total": len(wallets), "checked": checked, "failed": failed, "skipped": skipped, "active7": active7,
            "chains": sorted(sc["explorers"]), "http": {"ok": STATS["ok"], "err": dict(STATS["err"])}, "tokens": top, "venues": venues[:12], "recent": recent[:40]}
