# Compare saved OpenSearch responses

Run this example from the repository root with Python 3.9 or later.
It creates two synthetic [Search API](https://docs.opensearch.org/latest/api-reference/search-apis/search/)
responses per query in a fresh temporary directory. No cluster is needed.

```sh
work=$(mktemp -d)
python3 - "$work" <<'PY'
import json
import sys
from pathlib import Path

work = Path(sys.argv[1])
(work / "queries.csv").write_text(
    "query_id,decision_at\nq1,2026-12-01T00:00:00Z\nq2,2026-12-01T00:00:00Z\n"
)
(work / "judgments.csv").write_text("query_id,item_id,relevance\nq1,Z,1\nq1,A,0\nq2,Y,1\n")
for arm, q1, q2 in [("baseline", ["Z", "A"], []), ("challenger", ["A", "Z"], ["Y"])]:
    (work / arm).mkdir()
    for query, ids in [("q1", q1), ("q2", q2)]:
        hits = [{"_id": item, "_score": 1} for item in ids]
        result = {"timed_out": False, "_shards": {"failed": 0}, "hits": {"hits": hits}}
        (work / arm / f"{query}.json").write_text(json.dumps(result))
PY

exporter=examples/opensearch-export/export.py
python3 "$exporter" "$work/queries.csv" "$work/baseline" "$work/baseline.csv"
python3 "$exporter" "$work/queries.csv" "$work/challenger" "$work/challenger.csv"
python3 ranking_eval_audit.py "$work/queries.csv" "$work/challenger.csv" \
  --baseline "$work/baseline.csv" --judgments "$work/judgments.csv" \
  --k 1 2 --per-query-csv "$work/pairs.csv"
cat "$work/pairs.csv"
```

Both runs use the same fixed cohort and independent judgments. A complete,
empty response produces zero candidate rows, so q2 counts as a baseline miss.
Each hit's one-based position becomes `serving_rank` to preserve exact score ties.

| Query | Relevant ID | Baseline | Challenger | Change in Recall@1 |
| --- | --- | --- | --- | --- |
| q1 | Z | Z, A | A, Z | −1 |
| q2 | Y | empty | Y | +1 |

Mean Recall@1 stays at 0.5. Mean candidate recall rises from 1/2 to 2/2.
Each query has one relevant item, so mean nDCG@2 rises from (1 + 0)/2 = 0.5
to (1/log2(3) + 1)/2 ≈ 0.815465.

For your own files, use one `<query_id>.json` per run directory and query.
Use ASCII letters, digits, underscores or hyphens for query IDs, and keep
decision times fixed. Map index-scoped `_id` values to shared judgment IDs
before conversion. Capture both runs at the same depth in descending score
order. Field sorting can return null scores or a different order. This
exporter requires finite numeric `_score` values. Recollect timed-out,
early-terminated or shard-failed searches before comparing the runs.
