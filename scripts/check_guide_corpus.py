"""Run every champion through four modes, including all rarity/pairing constraints."""
import json
from pathlib import Path
import statistics
import sys
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ai.guide import GuideService, DATA

service = GuideService()
times = []
cases = 0
whitelist = {i["id"] for i in service.mayhem["items"]}
for champion in service.champions.values():
    for mode in ("sr", "aram", "mayhem", "mayhem_classic"):
        start = time.perf_counter()
        result = service.analyze(champion["key"], ["Soraka", "Ahri"], mode=mode)
        times.append((time.perf_counter() - start) * 1000)
        assert len(result["phases"]) == 3
        assert result["items"]["candidates"], (champion["id"], mode)
        for item in result["items"]["candidates"]:
            assert item["maps"].get("11" if mode == "sr" else "12")
            assert not item.get("requiredChampion") or item["requiredChampion"] == champion["id"]
            if mode.startswith("mayhem"):
                assert item["id"] in whitelist
        if result["augments"]:
            pool = "KIWI_JADE" if mode == "mayhem_classic" else "KIWI"
            assert all(pool in a["pools"] for a in result["augments"]["suggestions"])
            for rarity, rows in result['mayhemBoard']['groups'].items():
                for augment in rows:
                    assert augment['rarity'] == rarity and pool in augment['pools']
                    assert not augment['cautions']
                    for item in augment['items']:
                        assert item['id'] in whitelist and item['maps'].get('12')
                        assert not item.get('requiredChampion') or item['requiredChampion'] == champion['id']
        cases += 1
report = {"cases": cases, "champions": len(service.champions), "modes": 4,
          "medianMs": round(statistics.median(times), 2),
          "p95Ms": round(sorted(times)[int(len(times) * .95)], 2),
          "snapshotBytes": sum(p.stat().st_size for p in DATA.glob("*.json")),
          "runtime": sys.version.split()[0], "trainedModel": False,
          "scope": "Offline references and rule consistency; no live-game effectiveness claim."}
print(json.dumps(report))
