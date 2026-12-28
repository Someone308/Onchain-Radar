"""Alert rules and Telegram delivery.

Every rule returns (key, text). A key is sent at most once per cooldown window,
remembered in state["sent"]. Without TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID the
alerts are only written to latest.json (shown on the dashboard).
"""
import datetime as dt, html, json, os, urllib.request


def _k(v):
    a = abs(v)
    return f"${v/1e6:.1f}M" if a >= 1e6 else f"${v/1e3:.0f}k" if a >= 1e3 else f"${v:.0f}"


def _m(v):
    return f"${v/1000:.2f}B" if abs(v) >= 1000 else f"${v:.1f}M"


def rules(data, state, cfg):
    A = cfg["alerts"]
    T = set(cfg["targets"])
    today = dt.datetime.now(dt.timezone.utc).date()
    out = []

    # 1. stablecoin inflow into a chain (clean liquidity)
    for c in data.get("chains") or []:
        s7, st = c.get("s7"), c.get("st")
        if s7 is None or not st:
            continue
        share = s7 / max(st - s7, 1e-9) * 100
        if s7 >= A["stables_inflow_7d_musd"] or (share >= A["stables_inflow_7d_pct"] and s7 >= 5):
            tgt = " ★" if c["n"] in T else ""
            out.append((f"stables:{c['n']}",
                        f"💧 <b>{html.escape(c['n'])}{tgt}</b>: стейблы +{_m(s7)} за 7 дней (+{share:.0f}%). "
                        f"Всего {_m(st)}. TVL 30д {c.get('t30')}%."))

    # 2. launchpads from DefiLlama
    for p in data.get("launchpads") or []:
        chains = [x[0] for x in p.get("bc") or []]
        on_t = [x for x in chains if x in T]
        where = ", ".join(chains[:3]) or "?"
        age = None
        if p.get("first"):
            age = (today - dt.date.fromisoformat(p["first"])).days
        if age is not None and age <= A["new_launchpad_max_age_days"] and p["f1"] >= A["new_launchpad_min_fees24h"]:
            out.append((f"lp_new:{p['slug']}",
                        f"🚀 <b>Новый лаунчпад {html.escape(p['n'])}</b> ({html.escape(where)}): {age} дн., "
                        f"комиссии {_k(p['f1'])} за сутки, {_k(p['f7'])} за неделю. Паттерн Pons V2."))
        if on_t and p["f7"] >= A["accel_min_fees7d"] and (p.get("c7") or 0) >= A["accel_min_growth_pct"]:
            out.append((f"lp_accel:{p['slug']}",
                        f"📈 <b>{html.escape(p['n'])}</b> ({html.escape(where)}): комиссии {_k(p['f7'])} за 7д, "
                        f"+{p['c7']}% к прошлой неделе."))
        peak = p.get("peak") or 0
        cur_day = p["f7"] / 7
        if (on_t and peak >= A["fade_min_peak_day"] and (p.get("c7") or 0) <= A["fade_drop_pct"]
                and cur_day <= peak * A["fade_vs_peak"] and p["f7"] >= A["fade_min_fees7d"]):
            out.append((f"lp_fade:{p['slug']}",
                        f"🔻 <b>{html.escape(p['n'])}</b> ({html.escape(where)}) затухает: {p['c7']}% н/н, "
                        f"в день ~{_k(cur_day)} против пика {_k(peak)}. Edge выдыхается, ищи следующую площадку."))

    # 3. new venues on target chains from GeckoTerminal
    for chain, g in (data.get("gecko") or {}).items():
        for d in g.get("dexes", []):
            fresh = d.get("first_seen") and (today - dt.date.fromisoformat(d["first_seen"])).days <= 1
            if fresh and not d.get("baseline") and d["liquid"] >= A["new_venue_min_liquid_pools"]:
                top = ", ".join(html.escape(p["name"] or "?") for p in d["top"][:3])
                out.append((f"venue:{chain}:{d['dex']}",
                            f"🆕 <b>{html.escape(chain)}</b>: новая площадка <b>{html.escape(d['dex'])}</b>, "
                            f"{d['liquid']} пулов с ликвидностью, объём {_k(d['v24'])}/сутки. {top}"))
            if d.get("launchpad_like") and d["new24_liquid"] >= 3:
                out.append((f"lp_hot:{chain}:{d['dex']}",
                            f"🔥 <b>{html.escape(chain)} / {html.escape(d['dex'])}</b>: {d['new24_liquid']} новых пулов "
                            f"за сутки с ликвидностью и покупателями, объём {_k(d['v24'])}."))

    # 4. ETH into canonical bridges
    for chain, b in ((data.get("bridges") or {}).get("chains") or {}).items():
        if b.get("shared_with"):
            continue
        d1, eth = b.get("eth_d1"), b.get("eth")
        if d1 and eth and d1 / max(eth - d1, 1e-9) * 100 >= A["bridge_eth_inflow_1d_pct"]:
            out.append((f"bridge:{chain}",
                        f"🌉 <b>{html.escape(chain)}</b>: +{d1:,.0f} ETH в канонический мост за сутки (всего {eth:,.0f} ETH)."))
    # 5. chain ignition: breadth of x2 tokens jumps (the Ink pattern)
    for chain, tk in (data.get("tokens") or {}).items():
        b = tk.get("breadth") or []
        if len(b) >= 8:
            now_n, wk_n = b[-1][1], b[-8][1]
            if now_n >= 3 and now_n >= wk_n + 2:
                top = sorted([r for r in tk.get("tokens", []) if r.get("ch7") is not None], key=lambda r: -r["ch7"])[:3]
                names = ", ".join(f"{html.escape(r['sym'])} {r['ch7']:+.0f}%" for r in top)
                out.append((f"ignite:{chain}",
                            f"🔥 <b>{html.escape(chain)} разгорается</b>: {now_n} токенов x2 за 7 дней (неделю назад {wk_n}). {names}"))
        for r in tk.get("tokens", []):
            if (r.get("ch7") or 0) >= 100 and r["liq"] >= 50000 and r["buyers"] >= 100:
                out.append((f"tok:{chain}:{r['token']}",
                            f"⚡ <b>{html.escape(r['sym'])}</b> ({html.escape(chain)}): {r['ch7']:+.0f}% за 7д, капа {_k(r['mc'])}, "
                            f"ликвидность {_k(r['liq'])}, {r['buyers']} покупателей за 24ч."))
    return out


def send_telegram(text):
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not tok or not chat:
        return False
    body = json.dumps({"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/sendMessage", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=20).read()
        return True
    except Exception as e:
        print(f"telegram error: {type(e).__name__}")
        return False


def run_alerts(data, state, cfg):
    sent = state.setdefault("sent", {})
    now = dt.datetime.now(dt.timezone.utc)
    cool = dt.timedelta(hours=cfg["alerts"]["cooldown_hours"])
    fired = []
    for key, text in rules(data, state, cfg):
        last = sent.get(key)
        if last and now - dt.datetime.fromisoformat(last) < cool:
            continue
        ok = send_telegram(text)
        sent[key] = now.isoformat()
        fired.append({"t": now.isoformat(timespec="minutes"), "key": key, "text": text, "tg": ok})
    log = (state.get("alert_log") or []) + fired
    state["alert_log"] = log[-60:]
    for k in [k for k, v in sent.items() if now - dt.datetime.fromisoformat(v) > dt.timedelta(days=14)]:
        del sent[k]
    return state["alert_log"][::-1]
