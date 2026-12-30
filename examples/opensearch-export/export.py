"""Convert one complete, score-sorted OpenSearch response per query to candidate CSV."""

import csv
import json
import math
import re
import sys
from pathlib import Path

queries, responses, output = map(Path, sys.argv[1:])
with queries.open(encoding="utf-8-sig", newline="") as source:
    query_ids = [row["query_id"] for row in csv.DictReader(source)]

rows = []
for query_id in query_ids:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", query_id):
        raise ValueError(f"Expected a filename-safe query ID: {query_id!r}")
    path = responses / f"{query_id}.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload["timed_out"] or payload["_shards"]["failed"] or payload.get("terminated_early"):
        raise ValueError(f"Incomplete search response: {path}")
    for position, hit in enumerate(payload["hits"]["hits"], 1):
        score = hit["_score"]
        if type(score) not in (int, float) or not math.isfinite(score):
            raise ValueError(f"Expected a finite _score: {path}")
        rows.append((query_id, hit["_id"], score, position))

with output.open("x", encoding="utf-8", newline="") as target:
    writer = csv.writer(target, lineterminator="\n")
    writer.writerow(["query_id", "item_id", "score", "serving_rank"])
    writer.writerows(rows)
