"""Offline test of the fast loop: fake Blockscout + GeckoTerminal answers,
real latest.json if present (else a tiny synthetic one)."""
import datetime as dt, json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "radar"))
import collect, fast, smart  # noqa: E402

NOW = dt.datetime(2027, 1, 2, 12, 0, tzinfo=dt.timezone.utc)
TOK = "0x" + "ab" * 20
W1, W2 = "0x" + "11" * 20, "0x" + "22" * 20


def fake(url, *a, **k):
    if "/transactions?filter=from" in url:
        w = url.split("/addresses/")[1].split("/")[0]
        return {"items": [{"hash": "0xtx" + w[-4:], "status": "ok"}, {"hash": "0xsell" + w[-4:], "status": "ok"}]}
    if "/token-transfers" in url:
        w = url.split("/addresses/")[1].split("/")[0]
        items = [{"timestamp": "2027-01-02T09:00:00.000000Z", "transaction_hash": "0xtx" + w[-4:],
                  "token": {"symbol": "MOON", "name": "Moon", "address_hash": TOK}, "from": {"hash": "0xpool"}, "to": {"hash": w}},
                 {"timestamp": "2027-01-02T09:05:00.000000Z", "transaction_hash": "0xairdrop",
                  "token": {"symbol": "SPAM", "name": "Spam", "address_hash": "0x" + "cd" * 20}, "from": {"hash": "0xx"}, "to": {"hash": w}},
                 {"timestamp": "2027-01-02T08:00:00.000000Z", "transaction_hash": "0xtx" + w[-4:],
                  "token": {"symbol": "WETH", "name": "WETH", "address_hash": "0x" + "ee" * 20}, "from": {"hash": w}, "to": {"hash": "0xpool"}}]
        if w == W2:
            items.append({"timestamp": "2027-01-02T11:00:00.000000Z", "transaction_hash": "0xsell" + w[-4:],
                          "token": {"symbol": "MOON", "name": "Moon", "address_hash": TOK}, "from": {"hash": w}, "to": {"hash": "0xpool"}})
        return {"items": items}
    if "tokens/multi" in url:
        addrs = url.split("/multi/")[1].split("?")[0].split(",")
        return {"data": [{"attributes": {"address": a, "price_usd": "0.002", "market_cap_usd": "800000", "total_reserve_in_usd": "90000",
                                         "volume_usd": {"h24": "150000"}},
                          "relationships": {"top_pools": {"data": [{"id": "p1"}]}}} for a in addrs],
                "included": [{"id": "p1", "attributes": {"address": "0xpool", "reserve_in_usd": "90000", "pool_created_at": "2026-12-30T00:00:00Z",
                                                         "transactions": {"h24": {"buyers": 300, "sellers": 120}}, "price_change_percentage": {"h24": "12"}},
                              "relationships": {"dex": {"data": {"id": "uniswap-v4-ink"}}}}]}
    return None


def run():
    tmp = tempfile.mkdtemp()
    wfile = os.path.join(tmp, "w.txt")
    open(wfile, "w").write(f"C {W1[2:]} I 100 50 100 5d\nG {W2[2:]} I 50 20 300 3d\nC {'33'*20} E 10 10 10 1d\n")
    orig = smart.load_wallets
    smart.load_wallets = lambda path=None: orig(wfile)
    fast.OUT, fast.STATE = os.path.join(tmp, "fast.json"), os.path.join(tmp, "fs.json")
    real = "/tmp/now.json"
    if os.path.exists(real):
        fast.MAIN = real
    else:
        fast.MAIN = os.path.join(tmp, "l.json")
        json.dump({"targets": ["Ink"], "heat": {"Ink": {"score": 70, "reasons": ["a"]}}, "chains": [], "tokens": {}, "launchpads": []},
                  open(fast.MAIN, "w"))
    out = fast.main(fetch=fake, now=NOW)
    S = out["smart"]
    assert S["checked"] == 2 and S["skipped"] == 1, S
    t = S["tokens"][0]
    assert t["sym"] == "MOON" and t["wallets"] == 2 and t["core"] == 1 and t["exited"] == 1, t
    assert all(x["sym"] != "SPAM" for x in S["tokens"]), "airdrop must be ignored"
    ids = [i["id"] for i in out["ideas"]["candidates"]]
    assert f"Ink:{TOK}" in ids, ids[:5]
    # second run 25h later: journal gets 24h return
    out2 = fast.main(fetch=fake, now=NOW + dt.timedelta(hours=25))
    st = json.load(open(fast.STATE))
    assert st["track"] and any("r24h" in e for e in st["track"]), st["track"][:2]
    m = next(i for i in out2["ideas"]["candidates"] if i["id"] == f"Ink:{TOK}")
    print("MOON", m["score"], m["stage"], m["why"], m["risks"])
    print("today:")
    for i in out2["ideas"]["today"]:
        print(f"  {i['score']:>3} {i['strength']:<8} {i['title']:<40} {i['stage']}")
        for w in i["why"][:3]:
            print("       +", w)
        for r in i["risks"][:2]:
            print("       !", r)
    print("week themes:", *out2["ideas"]["week"]["themes"], sep="\n  ")
    print("new72:", {k: len(v) for k, v in out2["ideas"]["new72"].items()})
    print("cbqueue:", [(r["sym"], r["chain"], r["score"]) for r in out2["ideas"]["cbqueue"]])
    print("journal:", out2["journal"]["stats"])
    print("OK")


if __name__ == "__main__":
    run()
