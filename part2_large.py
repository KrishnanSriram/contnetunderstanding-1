"""Part 2: read a longer document, whole or in page ranges.

    python src/part2_large.py samples/large/risk-report-q2.pdf
    python src/part2_large.py samples/large/risk-report-q2.pdf --split 5
"""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pypdf import PdfReader

from cu import analyze, make_client, save

args = argparse.ArgumentParser()
args.add_argument("path", type=Path)
args.add_argument("--split", type=int, help="pages per call")
args = args.parse_args()

total = len(PdfReader(args.path).pages)
size = args.split or total
ranges = [f"{a}-{min(a + size - 1, total)}" for a in range(1, total + 1, size)]
folder = Path("out/part2/split" if args.split else "out/part2")
client = make_client()


def run(pages):
    done = folder / f"{args.path.stem}.{pages}.json"
    if done.exists():  # a rerun repeats only what failed
        print(f"pages {pages}: already done")
        return json.loads(done.read_text())
    record = analyze(client, "prebuilt-layout", args.path, pages)
    save(record, done)
    print(f"pages {pages}: {record['seconds']} s")
    return record


start = time.perf_counter()
with ThreadPoolExecutor(max_workers=4) as pool:
    records = list(pool.map(run, ranges))  # keeps page order

print("-" * 60)
print("Calls :", len(records))
print("Pages :", sum(len(r["content"].get("pages", [])) for r in records), "of", total)
print("Tables:", sum(len(r["content"].get("tables", [])) for r in records))
print("Text  :", sum(len(r["content"]["markdown"]) for r in records), "characters")
print("Time  :", round(time.perf_counter() - start, 1), "seconds")
