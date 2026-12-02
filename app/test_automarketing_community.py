"""Community size is a dated account observation, with independent opening and current balances."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from automarketing import measurement, planning
from automarketing.store import Store, atomic_json, load_json


@patch("automarketing.measurement.utc", return_value="2026-11-25T13:30:00Z")
class CommunityImportTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.s = Store(self.root)
        self.addCleanup(self.s.close)
        path = Path(__file__).resolve().parents[1] / "examples" / "automarketing" / "qtc-brief.json"
        self.brief = load_json(path)
        self.brief["targets"]["target_definition"] = "total"
        self.cid = planning.register(self.s, self.brief)
        self.data = {"channel":"facebook", "community_id":"test-group", "kind":"observed", "members_total":25,
                     "as_of":"2026-11-24T00:00:00+07:00", "source_ref":"Synthetic admin snapshot, locally exercised"}

    def put(self, data=None, **kwargs):
        return measurement.import_members(self.s, self.cid, self.data if data is None else data, **kwargs)

    def result(self):
        return measurement.report(self.s, self.cid)["membership"]["facebook"]

    def test_observations_arrive_out_of_order_and_can_decrease(self, clock):
        self.put({**self.data, "members_total":20, "as_of":"2026-11-25T09:00:00+07:00"})
        self.assertIsNone(self.result()["net_change"])
        rid = self.put(baseline=True)
        self.assertEqual(self.put({**self.data, "as_of":"2026-11-23T17:00:00Z"}, baseline=True), rid)
        self.assertEqual((self.result()["latest"],self.result()["net_change"],self.result()["target_progress"]), (20,-5,.02))
        replacement = self.put({**self.data, "members_total":24}, baseline=True, replaces=rid)
        self.assertEqual(self.result()["baseline_reading"], replacement)
        self.assertEqual(self.result()["net_change"], -4)
        self.assertIsNone(measurement.report(self.s, self.cid)["membership"]["zalo"]["latest"])

    def test_stale_conflicting_fixture_future_and_other_group(self, clock):
        self.put({**self.data, "kind":"fixture","members_total":999})
        self.assertIsNone(self.result()["latest"])
        rid = self.put(baseline=True)
        for change, opts in [({"members_total":30}, {"baseline":True}), ({"community_id":"another"}, {}),
                             ({"as_of":"2026-11-25T13:30:01Z"}, {}), ({"as_of":"2026-11-23T16:59:59Z"}, {}),
                             ({"as_of":"2026-11-25T09:00:00Z"},{"baseline":True}), ({"members":"identities"}, {}),
                             ({"as_of":"2026-11-24T19:00:00Z"},{"replaces":rid}), ({"members_total":True}, {})]:
            with self.assertRaises(ValueError):
                self.put({**self.data, **change}, **opts)
        self.put({**self.data,"members_total":0}, baseline=True, replaces=rid)
        with self.assertRaises(ValueError):
            self.put({**self.data,"members_total":1}, baseline=True, replaces=rid)
        self.assertEqual(self.result()["latest"], 0)

    def test_preserves_filled_form_and_confirms_one_receipt_across_writers(self, clock):
        path = Path(measurement.community_forms(self.s,self.cid)["forms"]["facebook"])
        atomic_json(path, self.data)
        measurement.community_forms(self.s,self.cid)
        self.assertEqual(load_json(path), self.data)
        def submit(_):
            with closing(Store(self.root)) as s:
                return measurement.import_members(s,self.cid,load_json(path),baseline=True)
        with ThreadPoolExecutor(2) as pool:
            ids = list(pool.map(submit, range(2)))
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(self.s.db.execute("SELECT count(*) FROM event WHERE kind='community.count_imported'").fetchone()[0],1)

    def test_legacy_future_and_conflicting_counts_never_drive_progress(self, clock):
        row = {"metric":"members_total","kind":"observed","attribution":"owned_verified","source":"legacy",
               "destination":"facebook","value":4,"id":"a","as_of":"2026-11-24T12:00:00Z"}
        measurement.record(self.s,self.cid,row)
        measurement.record(self.s,self.cid,{**row,"id":"b","value":9})
        with self.assertRaises(ValueError):
            measurement.record(self.s,self.cid,{**row,"id":"future","as_of":"2026-12-01T12:00:00Z"})
        older_database = {**row,"id":"future","as_of":"2026-12-01T12:00:00Z","value":800}
        self.s.db.execute("INSERT INTO measurement VALUES(?,?,?)",(self.cid,"future",json.dumps(older_database)))
        self.assertTrue(self.result()["conflicting_totals"])
        self.assertIsNone(self.result()["target_progress"])
        self.put()
        self.assertEqual(self.result()["latest"],25)

