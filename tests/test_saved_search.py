import csv
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "examples" / "opensearch-export" / "export.py"


class SavedSearchTest(unittest.TestCase):
    def test_query_csv_with_utf8_bom(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            queries = work / "queries.csv"
            queries.write_text(
                "query_id,decision_at\nq1,2026-12-01T00:00:00Z\n", encoding="utf-8-sig"
            )
            response = {
                "timed_out": False, "_shards": {"failed": 0},
                "hits": {"hits": [{"_id": "Z", "_score": 1}]},
            }
            (work / "q1.json").write_text(json.dumps(response), encoding="utf-8")
            output = work / "candidates.csv"
            subprocess.run(
                [sys.executable, "-I", "-B", "-S", EXPORT, queries, work, output], check=True
            )
            with output.open(encoding="utf-8", newline="") as source:
                self.assertEqual(list(csv.reader(source)), [
                    ["query_id", "item_id", "score", "serving_rank"],
                    ["q1", "Z", "1", "1"],
                ])

    def test_reversed_tie_and_empty_result(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            python = [sys.executable, "-I", "-B", "-S"]
            queries = work / "queries.csv"
            queries.write_text(
                "query_id,decision_at\nq1,2026-12-01T00:00:00Z\nq2,2026-12-01T00:00:00Z\n",
                encoding="utf-8",
            )
            labels = work / "judgments.csv"
            labels.write_text(
                "query_id,item_id,relevance\nq1,Z,1\nq1,A,0\nq2,Y,1\n", encoding="utf-8"
            )
            runs = {
                "baseline": {"q1": ["Z", "A"], "q2": []},
                "challenger": {"q1": ["A", "Z"], "q2": ["Y"]},
            }
            for arm, results in runs.items():
                saved = work / arm
                saved.mkdir()
                for qid, ids in results.items():
                    hits = [{"_id": item, "_score": 1} for item in ids]
                    response = {
                        "timed_out": False, "_shards": {"failed": 0}, "hits": {"hits": hits},
                    }
                    (saved / f"{qid}.json").write_text(json.dumps(response), encoding="utf-8")
                subprocess.run(
                    [*python, EXPORT, queries, saved, work / f"{arm}.csv"],
                    check=True,
                )

            pairs = work / "pairs.csv"
            report = json.loads(subprocess.check_output([
                *python, ROOT / "ranking_eval_audit.py", queries, work / "challenger.csv",
                "--judgments", labels, "--baseline", work / "baseline.csv",
                "--k", "1", "2", "--per-query-csv", pairs,
            ]))
            old, new = report["baseline"], report["challenger"]
            self.assertEqual(report["cohort"]["metric_queries"], 2)
            self.assertEqual(old["empty_candidate_query_ids"], ["q2"])
            self.assertEqual(new["empty_candidate_query_ids"], [])
            self.assertEqual([r["metrics"]["1"]["recall"] for r in (old, new)], [0.5, 0.5])
            with pairs.open(encoding="utf-8", newline="") as source:
                changes = [(r["query_id"], float(r["delta_recall"]))
                           for r in csv.DictReader(source) if r["k"] == "1"]
            self.assertCountEqual(changes, [("q1", -1), ("q2", 1)])
            self.assertEqual([r["mean_candidate_recall"] for r in (old, new)], [0.5, 1.0])
            self.assertAlmostEqual(old["metrics"]["2"]["ndcg"], 0.5)
            self.assertAlmostEqual(new["metrics"]["2"]["ndcg"], (1 + 1 / math.log2(3)) / 2)

    def test_incomplete_search_is_not_a_miss(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            queries = work / "queries.csv"
            queries.write_text("query_id,decision_at\nq1,2026-12-01T00:00:00Z\n", encoding="utf-8")
            output = work / "candidates.csv"
            for override in ({"timed_out": True}, {"_shards": {"failed": 1}}, {"terminated_early": True}):
                with self.subTest(override=override):
                    response = {
                        "timed_out": False, "_shards": {"failed": 0},
                        "hits": {"hits": []}, **override,
                    }
                    (work / "q1.json").write_text(json.dumps(response), encoding="utf-8")
                    run = subprocess.run(
                        [sys.executable, "-I", "-B", "-S", EXPORT, queries, work, output],
                        capture_output=True, text=True,
                    )
                    self.assertNotEqual(run.returncode, 0)
                    self.assertIn("Incomplete search response", run.stderr)
                    self.assertFalse(output.exists())
