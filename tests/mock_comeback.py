import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "radar"))
import comeback, time
comeback.time.sleep = lambda s: None
CFG = json.load(open(os.path.join(os.path.dirname(__file__), "..", "config.json")))["comeback"]
def fetch(u):
    if "coins/markets" in u:
        if "category=ink-ecosystem" in u:
            return [{"id":"hookit","symbol":"hkt","name":"HOOKIT","image":"","current_price":0.0066,"market_cap":6.6e6,"ath":0.0078,"ath_date":"2026-12-25T00:00:00Z","ath_change_percentage":-15,"atl":0.00018,"atl_date":"2026-12-04T00:00:00Z","total_volume":5e5,"price_change_percentage_7d_in_currency":446},
                    {"id":"usd-coin","symbol":"usdc","name":"USDC","current_price":1,"market_cap":7e10,"ath":1.04}]
        if "category=pump-fun" in u and "page=1" in u:
            return [{"id":"old","symbol":"old","name":"Old","current_price":0.001,"market_cap":1e6,"ath":0.01,"ath_date":"2026-12-01T00:00:00Z","atl":0.0001},
                    {"id":"newx","symbol":"newx","name":"New","current_price":0.001,"market_cap":4e5,"ath":0.005,"ath_date":"2026-12-10T00:00:00Z","atl":0.0002,"price_change_percentage_7d_in_currency":80,"total_volume":2e5}]
        return []
    if "coins/list" in u:
        return [{"id":"hookit","platforms":{"ink":"0xAAA"}},{"id":"old","platforms":{"solana":"OLDpump"}},{"id":"newx","platforms":{"solana":"NEWpump"}}]
    if "tokens/multi" in u:
        out={"data":[],"included":[]}
        for a,cr in (("0xaaa","2026-12-01T00:00:00Z"),("OLDpump","2026-05-01T00:00:00Z"),("NEWpump","2026-12-05T00:00:00Z")):
            if a.lower() in u.lower():
                out["data"].append({"attributes":{"address":a,"price_usd":"0.0012" if a=="NEWpump" else None,"total_reserve_in_usd":"80000","volume_usd":{"h24":"150000"}},"relationships":{"top_pools":{"data":[{"id":"p"+a}]}}})
                out["included"].append({"id":"p"+a,"attributes":{"address":"pool"+a,"pool_created_at":cr,"reserve_in_usd":"80000","transactions":{"h24":{"buyers":250,"sellers":200}}}})
        return out
    if "/info" in u:
        return {"data":{"attributes":{"holders":{"count":1234,"distribution_percentage":{"top_10":"31.5"}}}}}
st={}
r=comeback.comeback_layer(st,fetch,CFG,print)
for i in r["items"]: print(i["chain"],i["sym"],i["athmc"],i["mc"],i["dd"],i["age_d"],i["score"],i["flags"],i["holders"])
assert {i["sym"] for i in r["items"]}=={"HKT","NEWX"}, "age filter / stable filter"
r2=comeback.comeback_layer(st,fetch,CFG,print,run_discovery=False); print("rerun",len(r2["items"]))
