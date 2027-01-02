"""Signal journal: every token idea and token alert is logged with its entry
price, then re-priced on each run. After 1h / 24h / 7d the return is frozen, so
the dashboard can show which kinds of signals actually pay."""
import datetime as dt, statistics

MARKS = (("r1h", 1), ("r24h", 24), ("r7d", 168))
TYPE_NAMES = {"smart": "Умные кошельки", "momentum": "Импульс токена", "comeback": "Камбэк",
              "confluence": "Совпадение слоёв", "alert": "Сигнал токена"}


def log_entry(state, typ, key, chain, token, sym, price, mc, score, now):
    if not price:
        return
    J = state.setdefault("track", [])
    day = now.date().isoformat()
    if any(e["key"] == key and e["type"] == typ and e["t0"][:10] == day for e in J):
        return  # one entry per signal per day
    J.append({"type": typ, "key": key, "chain": chain, "token": token, "sym": sym, "score": score,
              "t0": now.isoformat(timespec="minutes"), "p0": price, "mc0": mc, "p": price, "pmax": price, "pmin": price})


def reprice(state, price_fn, now):
    """price_fn(chain, [token]) -> {token: price}"""
    J = state.get("track") or []
    open_ = [e for e in J if "r7d" not in e]
    need = {}
    for e in open_:
        need.setdefault(e["chain"], set()).add(e["token"])
    prices = {}
    for chain, toks in need.items():
        for t, p in (price_fn(chain, sorted(toks)) or {}).items():
            prices[(chain, t)] = p
    for e in open_:
        p = prices.get((e["chain"], e["token"]))
        if not p:
            continue
        e["p"], e["pmax"], e["pmin"] = p, max(e["pmax"], p), min(e["pmin"], p)
        age_h = (now - dt.datetime.fromisoformat(e["t0"])).total_seconds() / 3600
        for k, h in MARKS:
            if k not in e and age_h >= h:
                e[k] = round((p / e["p0"] - 1) * 100, 1)
    cutoff = now - dt.timedelta(days=21)
    state["track"] = [e for e in J if dt.datetime.fromisoformat(e["t0"]) >= cutoff][-600:]


def _ret(e):
    return round((e["p"] / e["p0"] - 1) * 100, 1)


def summary(state, now):
    J = state.get("track") or []
    stats = []
    for typ in TYPE_NAMES:
        es = [e for e in J if e["type"] == typ]
        if not es:
            continue
        d24 = [e["r24h"] for e in es if "r24h" in e]
        mx = [round((e["pmax"] / e["p0"] - 1) * 100, 1) for e in es if "r24h" in e]
        stats.append({"type": typ, "name": TYPE_NAMES[typ], "n": len(es), "closed24": len(d24),
                      "med24": round(statistics.median(d24), 1) if d24 else None,
                      "hit24": round(sum(1 for x in d24 if x > 0) / len(d24) * 100) if d24 else None,
                      "x2": sum(1 for x in mx if x >= 100),
                      "best_max": max(mx) if mx else None})
    week = now - dt.timedelta(days=7)
    rows = []
    for e in J:
        if dt.datetime.fromisoformat(e["t0"]) < week:
            continue
        rows.append({k: e.get(k) for k in ("type", "chain", "token", "sym", "t0", "p0", "mc0", "score", "r1h", "r24h", "r7d")}
                    | {"now": _ret(e), "max": round((e["pmax"] / e["p0"] - 1) * 100, 1),
                       "min": round((e["pmin"] / e["p0"] - 1) * 100, 1), "type_name": TYPE_NAMES.get(e["type"], e["type"])})
    best = sorted(rows, key=lambda r: -r["max"])[:10]
    return {"since": min((e["t0"] for e in J), default=None), "total": len(J), "stats": stats,
            "best_week": best, "recent": sorted(rows, key=lambda r: r["t0"], reverse=True)[:30]}
