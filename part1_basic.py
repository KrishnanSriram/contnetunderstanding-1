import sys
from pathlib import Path

from cu import analyze, make_client, save

path = Path(sys.argv[1])
record = analyze(make_client(), "prebuilt-layout", path)
content = record["content"]
save(record, f"out/part1/{path.stem}.json")

print(content["markdown"])
print("-" * 60)
print("Pages :", len(content.get("pages", [])))
print("Tables:", len(content.get("tables", [])))
print("Time  :", record["seconds"], "seconds")
