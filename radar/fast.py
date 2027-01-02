"""Fast loop (every ~20 min): smart wallets -> ideas -> signal journal -> Telegram.

Reads the slow radar output (docs/data/latest.json), writes docs/data/fast.json
and its own state data/fast_state.json, so it never conflicts with collect.py.
"""
import datetime as dt, html, json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collect  # noqa: E402  (http helper, config)
import ideas as IDEAS  # noqa: E402
import smart as SMART  # noqa: E402
import track as TRACK  # noqa: E402
from alerts import send_telegram  # noqa: E402

ROOT = collect.ROOT
CFG = collect.CFG
MAIN = os.path.join(ROOT, "docs", "data", "latest.json")
OUT = os.path.join(ROOT, "docs", "data", "fast.json")
STATE = os.path.join(ROOT, "data", "fast_state.json")
log = collect.log


def _load(p, default):
    try:
        return json.load(open(p, encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def price_fn(fetch):
    def f(chain, toks):
        net = CFG["gecko_networks"].get(chain)
        if not net:
            return {}
        info = SMART.gt_tokens(fetch, net, toks, CFG["smart"]["gt_sleep"])
        return {t: v["price"] for t, v in info.items() if v.get("price")}
    return f


def tg_ideas(today, state, now):
    sent = state.setdefault("tg_sent", {})
    day = now.date().isoformat()
    n_today = sum(1 for v in sent.values() if v[:10] == day)
    out = []
    for i in today:
        if i["score"] < CFG["ideas"]["tg_min_score"] or n_today >= CFG["ideas"]["tg_max_per_day"]:
            continue
        last = sent.get(i["id"])
        if last and now - dt.datetime.fromisoformat(last) < dt.timedelta(hours=24):
            continue
        links = " · ".join(f'<a href="{html.escape(u)}">{html.escape(n)}</a>' for n, u in i["links"][:3] if u)
        text = (f"💡 <b>{html.escape(i['title'])}</b> ({i['strength']}, {i['score']}/100)\n"
                f"Стадия: {html.escape(i['stage'])}\n" + "\n".join("• " + html.escape(w) for w in i["why"][:4]) +
                ("\n⚠️ " + html.escape("; ".join(i["risks"][:2])) if i["risks"] else "") + (f"\n{links}" if links else ""))
        ok = send_telegram(text)
        sent[i["id"]] = now.isoformat()
        n_today += 1
        out.append({"t": now.isoformat(timespec="minutes"), "id": i["id"], "tg": ok})
    for k in [k for k, v in sent.items() if now - dt.datetime.fromisoformat(v) > dt.timedelta(days=7)]:
        del sent[k]
    return out


def main(fetch=None, now=None):
    fetch = fetch or collect.FETCH
    t0 = time.time()
    now = now or dt.datetime.now(dt.timezone.utc)
    D = _load(MAIN, {})
    st = _load(STATE, {})
    prev = _load(OUT, {})
    log("Smart wallets")
    try:
        S = SMART.smart_layer(fetch, CFG, log, now=now, efetch=None if fetch is collect.FETCH else fetch)
    except Exception as e:
        log(f"smart failed: {e!r}")
        S = prev.get("smart")
    log("Journal: re-price")
    try:
        TRACK.reprice(st, price_fn(fetch), now)
    except Exception as e:
        log(f"reprice failed: {e!r}")
    for r in (S or {}).get("tokens") or []:
        r["links"] = IDEAS.token_links(r["chain"], r["token"], r.get("pool"))
    tsum = TRACK.summary(st, now)
    log("Ideas")
    I = IDEAS.build(D, S, tsum, CFG, now)
    for c in I["candidates"]:
        if c["kind"] == "token" and c["score"] >= CFG["ideas"]["journal_min_score"]:
            TRACK.log_entry(st, c["type"], c["id"], c["chain"], c["token"], c["sym"], c["m"].get("price"),
                            c["m"].get("mc"), c["score"], now)
    for a in D.get("alerts") or []:
        if a["key"].startswith("tok:"):
            _, chain, tok = a["key"].split(":", 2)
            r = next((x for x in ((D.get("tokens") or {}).get(chain) or {}).get("tokens", []) if x["token"] == tok), None)
            if r and r.get("spark"):
                TRACK.log_entry(st, "alert", a["key"], chain, tok, r["sym"], r["spark"][-1], r.get("mc"), None, now)
    tsum = TRACK.summary(st, now)
    fired = tg_ideas(I["today"], st, now)
    out = {"asof": now.isoformat(timespec="seconds"), "main_asof": D.get("asof"), "smart": S,
           "ideas": I, "journal": tsum, "tg": fired}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    json.dump(st, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log(f"fast done in {time.time() - t0:.0f}s: {len(I['today'])} ideas, journal {tsum['total']}")
    return out


if __name__ == "__main__":
    main()
