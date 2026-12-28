"""Part 3: pull custom fields out of a folder of PDFs, and score them.

    python src/part3_custom.py invoice
    python src/part3_custom.py agreement
"""
import csv
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cu import analyze, make_client, save

MIN_CONFIDENCE = 0.7
kind = sys.argv[1]
files = sorted(Path("data", kind).glob("*.pdf"))
truth = json.loads(Path("data/truth.json").read_text())
client = make_client()


def plain(field):
    """Turn a typed field into an ordinary value: {"type": "number", "valueNumber": 5} -> 5"""
    value = field.get("value" + field["type"].capitalize())
    if value is None:
        return None
    if field["type"] == "array":
        return [plain(v) for v in value]
    if field["type"] == "object":
        return {k: plain(v) for k, v in value.items()}
    return value


def percent(text):
    """Turn "1.7%" into 1.7. Content Understanding returned 0.017 when the field was a number."""
    found = re.search(r"\d+(\.\d+)?", text)
    return float(found[0]) if found else text


def lowest(field):
    """The lowest confidence anywhere inside a field, so one weak invoice line is noticed."""
    inside = field.get("valueArray") or list((field.get("valueObject") or {}).values())
    if inside:
        return min(lowest(v) for v in inside)
    score = field.get("confidence")
    return 1 if score is None or plain(field) is None else score


def same(a, b):
    """Compare an extracted value with the right answer, ignoring case and spacing."""
    if a in (None, "") or b in (None, ""):
        return a in (None, "") and b in (None, "")
    if isinstance(b, list):
        return isinstance(a, list) and len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if isinstance(b, dict):
        return all(same(a.get(k), v) for k, v in b.items())
    if isinstance(b, (int, float)):
        return isinstance(a, (int, float)) and abs(a - b) < 0.005
    return " ".join(str(a).lower().split()) == " ".join(str(b).lower().split())


def run(path):
    record = analyze(client, kind, path)
    fields = record["content"].get("fields") or {}
    record["values"] = {k: plain(v) for k, v in fields.items()}
    for name, value in record["values"].items():
        if name.endswith("Percent") and isinstance(value, str):
            record["values"][name] = percent(value)
    record["review"] = [k for k, v in fields.items() if lowest(v) < MIN_CONFIDENCE]
    save(record, f"out/part3/{kind}/{path.stem}.json")
    return record


start = time.perf_counter()
with ThreadPoolExecutor(max_workers=4) as pool:
    records = list(pool.map(run, files))
elapsed = time.perf_counter() - start

columns = list(dict.fromkeys(k for r in records for k in r["values"]))
with open(f"out/part3/{kind}.csv", "w", newline="", encoding="utf-8") as f:
    sheet = csv.writer(f)
    sheet.writerow(["File", *columns, "Check these"])
    for r in records:
        cells = [r["values"].get(c) for c in columns]
        sheet.writerow([r["file"], *[json.dumps(c) if isinstance(c, list) else c for c in cells],
                        ", ".join(r["review"])])

right = total = 0
for r in records:
    for name, expected in truth.get(r["file"], {}).items():
        got = r["values"].get(name)
        total += 1
        if same(got, expected):
            right += 1
        else:
            print(f"MISS {r['file']} {name}: got {got!r}, expected {expected!r}")

print("-" * 60)
print("Files    :", len(records))
if total:
    print(f"Correct  : {right} of {total} fields ({right / total:.1%})")
print("To review:", sum(bool(r["review"]) for r in records), "files with a low-confidence field")
print("Time     :", round(elapsed, 1), "seconds")
print(f"Table    : out/part3/{kind}.csv")