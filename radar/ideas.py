"""Turns all radar layers into 3-5 ready trade ideas ("Сегодня"), a weekly
"what is working" digest, a new-in-72h detector and a comeback entry queue.

A token idea gets points from every layer that agrees: smart wallets buying,
price/volume momentum, comeback reversal, a hot chain. Two or more layers
agreeing = "совпадение" (confluence) and a bonus. Stage follows the narrative
cycle: smart money entry -> crowd -> distribution."""
import datetime as dt

SRC_NAMES = {"smart": "умные кошельки", "momentum": "импульс цены", "comeback": "камбэк"}
BB = {"Ink": "ink", "Elysium": "elysium", "Robinhood Chain": "robinhood"}
DF = {"Robinhood Chain": "robinhood", "Elysium": "elysium", "Ink": "ink", "Starknet": "starknet", "Solana": "sol"}
GT = {"Robinhood Chain": "robinhood", "Elysium": "elysium", "Ink": "ink", "Starknet": "starknet-alpha",
      "Solana": "solana", "X Layer": "x-layer"}
LLAMA = {"Robinhood Chain": "Robinhood%20Chain", "X Layer": "X%20Layer"}


def _k(v):
    if v is None:
        return "н/д"
    a = abs(v)
    return f"${v/1e6:.1f}M" if a >= 1e6 else f"${v/1e3:.0f}k" if a >= 1e3 else f"${v:.0f}"


def _p(v):
    return "н/д" if v is None else f"{v:+.0f}%"


def _ago(iso, now):
    try:
        h = (now - dt.datetime.fromisoformat(iso if "+" in iso else iso + "+00:00")).total_seconds() / 3600
    except Exception:
        return ""
    return f"{h:.0f} ч назад" if h >= 1 else "меньше часа назад"


def token_links(chain, token, pool=None):
    L = []
    if chain in BB:
        L.append(["Basedbot", f"https://basedbot.app/token/{BB[chain]}/{token}"])
    if chain in DF:
        L.append(["Defined", f"https://www.defined.fi/token/{DF[chain]}/{token}"])
    if chain == "Solana":
        L.append(["GMGN", f"https://gmgn.ai/sol/token/{token}"])
    if pool and chain in GT:
        L.append(["GeckoTerminal", f"https://www.geckoterminal.com/{GT[chain]}/pools/{pool}"])
    L.append(["DexScreener", f"https://dexscreener.com/search?q={token}"])
    return L


def _strength(s):
    return "сильная" if s >= 70 else "средняя" if s >= 50 else "слабая"


def token_candidates(D, S, cfg, now):
    I = cfg["ideas"]
    heat = D.get("heat") or {}
    C = {}

    def get(chain, token, sym):
        return C.setdefault(f"{chain}:{token.lower()}", {"chain": chain, "token": token.lower(), "sym": sym,
                                                        "pts": 0, "src": set(), "why": [], "risks": [], "m": {}})

    # 1. smart wallets
    for r in (S or {}).get("tokens") or []:
        c = get(r["chain"], r["token"], r["sym"])
        pts = min(50, r["core"] * 18 + r["good"] * 10) + (10 if r["wallets"] >= 2 else 0)
        c["pts"] += pts
        c["src"].add("smart")
        c["smart"] = r
        w = f"{r['wallets']} умн. кошел." + (f" (ядро {r['core']})" if r["core"] else "")
        wh = S["window_h"]
        win = f"{wh // 24} дн." if wh >= 48 else f"{wh} ч"
        c["why"].insert(0, f"{w} купили за {win}, последняя покупка {_ago(r['last'], now)}")
        if not r.get("fresh"):
            c["pts"] -= 10
        if r["exited"] and r["exited"] >= max(1, r["wallets"] / 2):
            c["pts"] -= 15
            c["risks"].append(f"умные уже продают: {r['exited']} из {r['wallets']} вышли")
        c["m"].update({k: r.get(k) for k in ("price", "mc", "liq", "v24", "ch24", "pool", "dex", "created", "img",
                                             "buyers24", "sellers24") if r.get(k) is not None})
    # 2. momentum from token leaders
    for chain, t in (D.get("tokens") or {}).items():
        for r in t.get("tokens") or []:
            ch7 = r.get("ch7")
            if ch7 is None or ch7 < I["mom_min_ch7"] or r["liq"] < I["min_liq"] or r["buyers"] < I["mom_min_buyers"]:
                continue
            c = get(chain, r["token"], r["sym"])
            c["pts"] += min(40, 10 + ch7 / 5) + (6 if r["buyers"] >= 300 else 0)
            c["src"].add("momentum")
            c["why"].append(f"цена {_p(ch7)} за 7д, {r['buyers']} покупателей за 24ч")
            if (r.get("vtrend") or 0) >= 50:
                c["pts"] += 8
                c["why"].append(f"объём 7д {_p(r['vtrend'])} к прошлой неделе")
            if r.get("ch24", 0) <= -25:
                c["risks"].append(f"сегодня {r['ch24']:+.0f}%")
            c["m"].setdefault("ch7", ch7)
            for k in ("mc", "liq", "v24", "ch24", "pool", "dex", "created"):
                c["m"].setdefault(k, r.get(k))
            c["m"].setdefault("buyers24", r.get("buyers"))
            c["m"].setdefault("sellers24", r.get("sellers"))
            c["m"].setdefault("price", (r.get("spark") or [None])[-1])
    # 3. comeback reversals
    for r in (D.get("comeback") or {}).get("items") or []:
        fl = r.get("flags") or []
        if (r.get("liq") or 0) < I["min_liq"] or "холдеры уходят" in fl:
            continue
        if not ("разворот" in fl or (r.get("c7") or 0) >= 25 or "новый ATH" in fl):
            continue
        c = get(r["chain"], r["addr"], r["sym"])
        c["src"].add("comeback")
        if "новый ATH" in fl:
            c["pts"] += 20 + (r.get("score") or 0) / 5
            c["why"].append(f"новый максимум, капа {_k(r.get('mc'))}")
        else:
            c["pts"] += min(40, 20 + (r.get("score") or 0) / 3)
            hc = f", холдеры {_p(r['holders_chg7'])} за 7д" if r.get("holders_chg7") is not None else ""
            c["why"].append(f"камбэк: {_p(r.get('dd'))} от ATH {_k(r.get('athmc'))}, 7д {_p(r.get('c7'))}{hc}")
        for k in ("price", "mc", "liq", "v24", "pool", "created", "img"):
            c["m"].setdefault(k, r.get(k))
        c["m"].setdefault("ch7", r.get("c7"))
        c["m"].setdefault("ch24", r.get("c24"))
        c["cb"] = r
    # 4. hot chain bonus, risks, stage
    out = []
    for key, c in C.items():
        h = (heat.get(c["chain"]) or {}).get("score")
        if h:
            c["pts"] += min(25, h / 4)
            if h >= 50:
                c["why"].append(f"сеть {c['chain'].replace(' Chain', '')} горячая: {h}/100")
        if len(c["src"]) >= 2:
            c["pts"] += 15
            c["why"].insert(0, "совпадение сигналов: " + ", ".join(SRC_NAMES[x] for x in sorted(c["src"])))
        m = c["m"]
        liq, mc = m.get("liq") or 0, m.get("mc") or 0
        if liq < I["min_liq"]:
            c["risks"].append(f"ликвидность всего {_k(liq)}")
            c["pts"] -= 10
        elif liq < 50000:
            c["risks"].append(f"мало ликвидности: {_k(liq)}")
        if liq and mc / liq > 25:
            c["risks"].append(f"тонкий стакан: капа в {mc/liq:.0f} раз больше ликвидности")
        if m.get("created"):
            try:
                age = (now.date() - dt.date.fromisoformat(m["created"][:10])).days
                if age <= 2:
                    c["risks"].append("токену меньше 2 дней")
            except ValueError:
                pass
        b, s = m.get("buyers24"), m.get("sellers24")
        if b is not None and s and s > b * 1.5:
            c["risks"].append(f"продавцов больше покупателей ({s} против {b})")
        try:
            top10 = float((c.get("cb") or {}).get("top10") or 0)
        except (TypeError, ValueError):
            top10 = 0
        if top10 > 50:
            c["risks"].append(f"топ-10 холдеров держат {top10:.0f}%")
        ch7 = m.get("ch7")
        sm = c.get("smart")
        if sm and sm["exited"] >= max(1, sm["wallets"] / 2) or (ch7 or 0) >= 300:
            stage = "Поздняя: раздача, умные выходят"
            c["pts"] -= 15
        elif sm and (ch7 is None or ch7 < 100):
            stage = "Ранняя: заходят умные деньги"
        elif (ch7 or 0) >= 80:
            stage = "Разгон: подключается толпа"
        elif "comeback" in c["src"]:
            stage = "Камбэк: повторный заход после просадки"
        else:
            stage = "Накопление"
        typ = "confluence" if len(c["src"]) >= 2 else next(iter(c["src"]))
        score = max(0, min(100, round(c["pts"])))
        out.append({"id": key, "kind": "token", "type": typ, "src": sorted(c["src"]), "chain": c["chain"],
                    "token": c["token"], "sym": c["sym"], "title": f"{c['sym']} · {c['chain'].replace(' Chain', '')}",
                    "score": score, "strength": _strength(score), "why": c["why"][:5], "risks": c["risks"][:4],
                    "stage": stage, "m": m, "smart": sm and {k: sm[k] for k in ("wallets", "core", "exited", "who")},
                    "links": token_links(c["chain"], c["token"], m.get("pool"))})
    return out


def market_candidates(D, cfg, now):
    I = cfg["ideas"]
    T = set(D.get("targets") or [])
    heat = D.get("heat") or {}
    out = []
    chains = {c["n"]: c for c in D.get("chains") or []}
    for n in T:
        h, c = heat.get(n) or {}, chains.get(n) or {}
        st, s7 = c.get("st") or 0, c.get("s7") or 0
        inflow = st and s7 >= max(5, st * 0.03)
        if (h.get("score") or 0) < I["chain_min_heat"] and not inflow:
            continue
        why = []
        if inflow:
            why.append(f"стейблы +${s7:.1f}M за 7 дней (всего ${st:.0f}M)")
        if (c.get("v7c") or 0) > 0:
            why.append(f"DEX-объём 7д {_p(c['v7c'])} к прошлой неделе (${c.get('v7') or 0:.0f}M)")
        if h.get("score"):
            why.append(f"оценка «где горячо»: {h['score']}/100")
        w14 = ((D.get("tokens") or {}).get(n) or {}).get("winners14")
        if w14:
            why.append(f"{w14} токенов сделали x2 за 14 дней")
        score = max(h.get("score") or 0, 55 if inflow else 0)
        out.append({"id": f"chain:{n}", "kind": "chain", "type": "chain", "chain": n,
                    "title": f"Сеть {n.replace(' Chain', '')} прогревается", "score": score, "strength": _strength(score),
                    "why": why, "risks": ([] if inflow else ["притока стейблов нет, рост на обороте"]) +
                    ([f"за 30 дней стейблы {c['s30']:+.1f}M"] if (c.get("s30") or 0) < 0 else []) +
                    (["токенов x2 за 2 недели нет"] if not w14 else []),
                    "stage": "Приток ликвидности" if inflow else "Рост активности",
                    "m": {"st": st, "s7": s7, "v7": c.get("v7"), "v7c": c.get("v7c")},
                    "links": [["DefiLlama", f"https://defillama.com/chain/{LLAMA.get(n, n)}"],
                              ["GeckoTerminal", f"https://www.geckoterminal.com/{GT.get(n, '')}/pools"]]})
    for p in D.get("launchpads") or []:
        on = [x for x in p.get("bc") or [] if x[0] in T]
        if not on:
            continue
        f1, f7, c7 = p.get("f1") or 0, p.get("f7") or 0, p.get("c7")
        try:
            age = (now.date() - dt.date.fromisoformat(p["first"])).days if p.get("first") else None
        except ValueError:
            age = None
        new = age is not None and age <= 14 and f7 >= I["lp_new_min_f7"]
        accel = c7 is not None and c7 >= I["lp_min_growth"] and f7 >= I["lp_min_f7"]
        if not (new or accel):
            continue
        score = 60 if new else min(80, 40 + c7 / 5)
        chs = ", ".join(x[0].replace(" Chain", "") for x in on)
        why = [f"комиссии {_k(f7)} за 7д" + (f", {_p(c7)} к прошлой неделе" if c7 is not None else ""),
               f"за последние сутки {_k(f1)}"]
        if new:
            why.insert(0, f"новый лаунчпад, {age} дн. в DefiLlama")
        peak = p.get("peak")
        risks = []
        if peak and f1 and f1 < peak * 0.2:
            risks.append(f"в день в 5 раз меньше пика ({_k(peak)})")
        if f7 < 20000:
            risks.append("пока маленькие обороты")
        if f7 and f1 < f7 / 7 * 0.3:
            score -= 20
            risks.insert(0, f"за сутки всего {_k(f1)}: темп резко упал")
        out.append({"id": f"lp:{p['slug']}", "kind": "launchpad", "type": "launchpad", "chain": chs,
                    "title": f"Лаунчпад {p['n']} ({chs})", "score": round(score), "strength": _strength(score),
                    "why": why, "risks": risks, "stage": "Новый лаунчпад" if new else "Разгон лаунчпада",
                    "m": {"f1": f1, "f7": f7, "c7": c7}, "links": [["Сайт", p.get("u")], ["DefiLlama", f"https://defillama.com/protocol/{p['slug']}"]]})
    return out


def pick_today(cands, cfg):
    I = cfg["ideas"]
    s = sorted(cands, key=lambda c: -c["score"])
    for floor in (I["today_min_score"], I["today_min_score"] - 15):
        toks = [c for c in s if c["kind"] == "token" and c["score"] >= floor][: I["today_max_tokens"]]
        mkt = [c for c in s if c["kind"] != "token" and c["score"] >= floor][:2]
        pick = sorted(toks + mkt, key=lambda c: -c["score"])[: I["today_max"]]
        if len(pick) >= 3:
            return pick
    return pick


def week_digest(D, S, tsum, cfg, now):
    I = cfg["ideas"]
    T = D.get("targets") or []
    movers = []
    for chain, t in (D.get("tokens") or {}).items():
        for r in t.get("tokens") or []:
            if r.get("ch7") is not None and r["liq"] >= I["min_liq"]:
                movers.append({"chain": chain, "sym": r["sym"], "token": r["token"], "ch7": r["ch7"], "mc": r["mc"],
                               "liq": r["liq"], "dex": r["dex"], "buyers": r["buyers"], "vtrend": r.get("vtrend"),
                               "links": token_links(chain, r["token"], r.get("pool"))})
    movers.sort(key=lambda r: -r["ch7"])
    top = movers[:8]
    lps = []
    for p in D.get("launchpads") or []:
        on = [x for x in p.get("bc") or [] if x[0] in T]
        if on and (p.get("f7") or 0) >= 5000:
            lps.append({"n": p["n"], "chains": [x[0] for x in on], "f7": p["f7"], "c7": p.get("c7"), "f1": p.get("f1")})
    rising = sorted([p for p in lps if p["c7"] is not None], key=lambda p: -p["c7"])[:6]
    chains = sorted([{"n": c["n"], "v7": c.get("v7"), "v7c": c.get("v7c"), "s7": c.get("s7"),
                      "x2": ((D.get("tokens") or {}).get(c["n"]) or {}).get("winners14")}
                     for c in D.get("chains") or [] if c["n"] in T], key=lambda c: -(c["v7c"] or -999))
    # what is working: where do the week's winners come from
    themes = []
    win = [m for m in movers if m["ch7"] >= 50]
    if len(win) >= 3:
        by_chain, by_dex = {}, {}
        for m in win:
            by_chain[m["chain"]] = by_chain.get(m["chain"], 0) + 1
            by_dex[m["dex"]] = by_dex.get(m["dex"], 0) + 1
        bc = max(by_chain.items(), key=lambda x: x[1])
        themes.append(f"Больше всего токенов +50% за неделю на {bc[0].replace(' Chain', '')}: {bc[1]} из {len(win)}")
        bd = max(by_dex.items(), key=lambda x: x[1])
        if bd[1] >= 2:
            themes.append(f"Площадка недели: {bd[0]}, там {bd[1]} из {len(win)} растущих токенов")
    if rising:
        r0 = rising[0]
        themes.append(f"Быстрее всех растёт лаунчпад {r0['n']}: комиссии {_p(r0['c7'])} за неделю ({_k(r0['f7'])})")
    if chains and chains[0].get("v7c") is not None:
        c0 = chains[0]
        themes.append(f"DEX-объём быстрее всего растёт на {c0['n'].replace(' Chain', '')}: {_p(c0['v7c'])} к прошлой неделе")
    sv = (S or {}).get("venues") or []
    if sv:
        themes.append(f"Умные кошельки чаще всего торгуют на {sv[0]['dex']} ({sv[0]['chain'].replace(' Chain', '')}): "
                      f"{sv[0]['wallets']} кошельков, {sv[0]['tokens']} токенов")
    best = [b for b in (tsum or {}).get("best_week") or [] if b["max"] >= 20][:5]
    if best:
        b0 = best[0]
        themes.append(f"Лучший наш сигнал недели: {b0['sym']} ({b0['type_name']}), максимум {_p(b0['max'])} после сигнала")
    return {"themes": themes, "movers": top, "launchpads": rising, "chains": chains, "journal_best": best}


def new72(D, now):
    day3 = now.date() - dt.timedelta(days=3)
    T = set(D.get("targets") or [])
    lps = []
    for p in D.get("launchpads") or []:
        try:
            first = dt.date.fromisoformat(p["first"]) if p.get("first") else None
        except ValueError:
            first = None
        if first and first >= day3 - dt.timedelta(days=4) and (p.get("f1") or 0) > 0:
            lps.append({"n": p["n"], "first": p["first"], "f1": p.get("f1"), "f7": p.get("f7"),
                        "chains": [x[0] for x in p.get("bc") or []][:4], "target": any(x[0] in T for x in p.get("bc") or []),
                        "u": p.get("u")})
    lps.sort(key=lambda p: (-p["target"], -(p["f1"] or 0)))
    venues = []
    for chain, g in (D.get("gecko") or {}).items():
        for d in g.get("dexes") or []:
            try:
                fs = dt.date.fromisoformat(d["first_seen"]) if d.get("first_seen") else None
            except ValueError:
                fs = None
            if fs and fs >= day3 and not d.get("baseline") and d.get("liquid", 0) >= 1:
                venues.append({"chain": chain, "dex": d["dex"], "liquid": d["liquid"], "v24": d["v24"],
                               "launchpad_like": d.get("launchpad_like")})
    toks = []
    for chain, t in (D.get("tokens") or {}).items():
        for r in t.get("tokens") or []:
            try:
                cr = dt.date.fromisoformat(r["created"]) if r.get("created") else None
            except ValueError:
                cr = None
            if cr and cr >= day3 and r["liq"] >= 20000 and r["buyers"] >= 30:
                toks.append({"chain": chain, "sym": r["sym"], "token": r["token"], "created": r["created"],
                             "mc": r["mc"], "liq": r["liq"], "v24": r["v24"], "buyers": r["buyers"],
                             "links": token_links(chain, r["token"], r.get("pool"))})
    toks.sort(key=lambda r: (r["chain"] == "Solana", -r["v24"]))
    sol = [t for t in toks if t["chain"] == "Solana"][:3]
    toks = [t for t in toks if t["chain"] != "Solana"] + sol
    ym = now.strftime("%Y-%m")
    pm = (now.replace(day=1) - dt.timedelta(days=1)).strftime("%Y-%m")
    chains = [{"n": c["n"], "born": c.get("born"), "st": c.get("st"), "s7": c.get("s7"), "tvl": c.get("tvl")}
              for c in D.get("chains") or [] if c.get("born") in (ym, pm) and (c.get("st") or 0) >= 1]
    return {"launchpads": lps[:10], "venues": venues[:10], "tokens": toks[:10], "chains": chains}


def comeback_queue(D, cfg):
    I = cfg["ideas"]
    out = []
    for r in (D.get("comeback") or {}).get("items") or []:
        fl = r.get("flags") or []
        if (r.get("liq") or 0) < I["min_liq"] or "холдеры уходят" in fl:
            continue
        if not ("разворот" in fl or (r.get("c7") or 0) >= 20):
            continue
        sp = [x for x in r.get("spark") or [] if x]
        low = min(sp) if sp else None
        out.append({"chain": r["chain"], "sym": r["sym"], "token": r["addr"], "img": r.get("img"), "price": r.get("price"),
                    "mc": r.get("mc"), "athmc": r.get("athmc"), "dd": r.get("dd"), "c7": r.get("c7"),
                    "liq": r.get("liq"), "v24": r.get("v24"), "holders": r.get("holders"),
                    "holders_chg7": r.get("holders_chg7"), "score": r.get("score"), "flags": fl,
                    "low7": low, "stop": low * 0.9 if low else None,
                    "to_ath_x": round(r["athmc"] / r["mc"], 1) if r.get("mc") else None,
                    "links": token_links(r["chain"], r["addr"], r.get("pool"))})
    out.sort(key=lambda r: -(r["score"] or 0))
    return out[:8]


def build(D, S, tsum, cfg, now):
    cands = token_candidates(D, S, cfg, now) + market_candidates(D, cfg, now)
    today = pick_today(cands, cfg)
    return {"today": today, "candidates": sorted(cands, key=lambda c: -c["score"])[:25],
            "week": week_digest(D, S, tsum, cfg, now), "new72": new72(D, now), "cbqueue": comeback_queue(D, cfg)}
