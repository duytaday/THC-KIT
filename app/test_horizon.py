import json
import tempfile
import unittest
from pathlib import Path
from engine.horizon_bridge import build, run, write_brief


def item(key, **extra):
    return {"id": key, "title": "Nguồn tin", "source_type": "rss",
            "url": "https://example.org/" + key, "published_at": "2026-11-01T07:00:00+07:00", **extra}


class HorizonBriefTests(unittest.TestCase):
    def test_rank_before_limit_and_dedup(self):
        rows = [item("a"), item("b", url="https://example.org/a#section",
                                 processing={"analysis": {"score": 9.0, "summary": "test"}}),
                item("c", published_at="2026-11-03T00:00:00Z")]
        brief = build(rows, origin="raw_items.json", limit=1)
        self.assertEqual(brief["duplicate_items"], 1)
        self.assertEqual(brief["available_leads"], 2)
        self.assertEqual(brief["leads"][0]["id"], "b")
        self.assertEqual(brief["leads"][0]["status"], "NEEDS_SOURCE_REVIEW")

    def test_mcp_partial_page_and_invalid_row(self):
        data = {"run_id":"run-1", "stage":"filtered", "truncated":True, "count":9,
                "items":[item("a", url="file:///C:/x"), item("b")]}
        brief = build(data, origin="stage.json", limit=8)
        self.assertEqual(brief["invalid_items"], 1)
        self.assertTrue(brief["source"]["truncated"])
        self.assertEqual(brief["source"]["count"], 9)
        self.assertEqual(brief["leads"][0]["published_at"], "2026-11-01T00:00:00+00:00")

    def test_empty_vs_wrong_schema(self):
        self.assertEqual(build([], origin="no news", limit=1)["leads"], [])
        for data in ({}, [{"name": "not a Horizon item"}]):
            with self.assertRaises(ValueError):
                build(data, origin="bad", limit=8)

    def test_cli_retry_and_preserve_input(self):
        with tempfile.TemporaryDirectory() as temp:
            source, dest = (Path(temp) / name for name in ("raw_items.json", "research/brief.json"))
            source.write_text(json.dumps([item("a")]), encoding="utf-8")
            args = ["import", str(source), "--out", str(dest)]
            self.assertEqual(run(args), 0)
            first = dest.read_bytes()
            self.assertEqual(run(args), 0)
            self.assertEqual(dest.read_bytes(), first)
            with self.assertRaises(SystemExit):
                run(["import", str(source), "--out", str(source)])
            self.assertIsInstance(json.loads(source.read_text()), list)
            dest.write_text("{}", encoding="utf-8")
            with self.assertRaises(ValueError):
                write_brief({}, dest)
            self.assertEqual(dest.read_text(), "{}")
