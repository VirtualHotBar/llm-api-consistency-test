import hashlib
import json
import statistics
from pathlib import Path

def check(ok):
    if not ok:
        raise ValueError("Mismatch")

p = Path(__file__).resolve().parent
rows = [json.loads(line) for line in (p / "historical.jsonl").read_text().splitlines()]
check(len(rows) == len({r["x_request_id_sha256"] for r in rows}) == 18)
nums = []
for case in ("D1", "D2", "D3", "P1"):
    group = sorted([r for r in rows if r["case"] == case], key=lambda r: r["repeat"])
    check([r["repeat"] for r in group] == list(range(1, 4 if case == "P1" else 6)))
    f = "inputs/" + ("chatprob-p1" if case == "P1" else "chat-" + case.lower()) + ".json"
    data = (p / f).read_bytes()
    check(all(r["input_file"] == f and r["request_sha256"] == hashlib.sha256(data).hexdigest()
              and r["status"] == 200 and r["finish_reason"] == "stop" for r in group))
    if case == "P1":
        check(json.loads(data)["top_logprobs"] == 5 and json.loads(data)["logprobs"] is True)
        check(all(r["logprobs_state"] == "null" for r in group))
    else:
        vals = [r["reasoning_tokens"] for r in group]
        print(case, vals, "mean", statistics.mean(vals))
        nums.extend(vals)
check(statistics.median(nums) == 65 and min(nums) == 17 and max(nums) == 903)
print("18 samples checked, median", statistics.median(nums), "P1 null 3/3")
