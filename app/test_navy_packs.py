import unittest
from navy_components import CANDIDATE, LOCK, cpi_props
from navy_plan import STYLE_HASH, compile_plan, default_plan, style
from navy_planner import request
from test_navy import packet


class NavyPackTests(unittest.TestCase):
    def test_field_roll_requires_episode_asset_and_origin(self):
        from navy_components import VERSIONS
        from navy_plan import digest
        p = packet(("Cùng một giỏ hàng",))
        p["style_lock"] = VERSIONS["qtc-navy-editorial@1.4.0"]
        plan = default_plan(p)
        plan["scenes"][0].update(component="field-roll",props=dict(claim_id="",cue="none"))
        with self.assertRaisesRegex(ValueError,"MISSING_CUTAWAY"):
            compile_plan(p,plan)
        asset = dict(file="goods.mp4",sha256="c"*64,source_url="https://example.org/goods",
                     license="CC0",credit="Creator",in_ms=0,crop=[300,200,0,0],label="Giỏ hàng")
        p["cutaways"] = {"1":asset}
        plan["packet_hash"] = digest(p)
        self.assertEqual(compile_plan(p,plan)["scenes"][0]["cutaway"],asset)
        for key,value,reason in [("file","../goods.mp4","FILE"),("credit","","ORIGIN"),("in_ms",-2,"OFFSET")]:
            p["cutaways"]["1"] = {**asset,key:value}
            plan["packet_hash"] = digest(p)
            with self.assertRaisesRegex(ValueError,reason):
                compile_plan(p,plan)

    def test_longer_hold_is_a_separate_candidate(self):
        from navy_components import VERSIONS, pack_file
        longer = "qtc-navy-editorial@1.2.0"
        candidate = style(VERSIONS[longer])
        self.assertEqual(candidate["parent"], LOCK)
        self.assertEqual(candidate["stage"], "candidate")
        self.assertEqual(candidate["catalog"], style(LOCK)["catalog"])
        for name in ("real-return.js", "gsap.min.js"):
            self.assertEqual(pack_file(longer, name), pack_file(CANDIDATE, name))
        self.assertNotEqual(pack_file(longer, "index.html").read_bytes(),
                            pack_file(CANDIDATE, "index.html").read_bytes())

    def test_workspace_choice_is_bound_to_render_and_version(self):
        import hashlib, json, sqlite3, tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from contextlib import closing
        from evaluation_access import Access
        from navy_workspace import choose_style
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            ws = SimpleNamespace(root=root,evaluation_access=Access(root))
            sha = hashlib.sha256(b"preview").hexdigest()
            data = {"id":"demo","pack":"qtc-navy-editorial","cuts":[{"version":CANDIDATE,"sha256":sha}]}
            (root/"delivered-media").mkdir()
            file = root/"delivered-media"/(sha+".mp4")
            file.write_bytes(b"preview")
            with closing(sqlite3.connect(root/"delivered-outputs.sqlite")) as db,db:
                db.execute("CREATE TABLE navy_pair(id,payload)")
                db.execute("INSERT INTO navy_pair VALUES(?,?)",("demo",json.dumps(data)))
                db.execute("CREATE TABLE delivered(sha,asset)")
                db.execute("INSERT INTO delivered VALUES(?, '')",(sha,))
                db.execute("CREATE TABLE navy_style_choice(pack PRIMARY KEY,pair,sha,version)")
            with self.assertRaises(ValueError):
                choose_style(ws,{"pair":"demo","sha256":"other"})
            for _ in range(2):
                self.assertEqual(choose_style(ws,{"pair":"demo","sha256":sha}),data["cuts"][0])
            with closing(sqlite3.connect(root/"delivered-outputs.sqlite")) as db:
                self.assertEqual(db.execute("SELECT sha,version FROM navy_style_choice").fetchall(),[(sha,CANDIDATE)])
            file.write_bytes(b"changed")
            with self.assertRaises(FileNotFoundError):
                choose_style(ws,{"pair":"demo","sha256":sha})

    def test_family_versions_are_isolated(self):
        old, new = style(), style(LOCK)
        self.assertEqual(new["parent"], STYLE_HASH)
        self.assertEqual(new["id"], CANDIDATE)
        self.assertNotIn("cpi-source", old["catalog"])
        self.assertIn("real-return", new["catalog"])
        p = packet(("Lợi nhuận thực đã điều chỉnh lạm phát.",))
        plan = default_plan(p)
        plan["scenes"][0]["component"] = "real-return"
        with self.assertRaises(ValueError):
            compile_plan(p, plan)
        original_prefix = request(p)["prefix_sha256"]
        p["style_lock"] = LOCK
        self.assertNotEqual(original_prefix, request(p)["prefix_sha256"])
        plan = default_plan(p)
        plan["scenes"][0]["component"] = "real-return"
        self.assertEqual(compile_plan(p,plan)["style_lock"], LOCK)

    def test_historical_and_assumed_rates_are_distinct(self):
        assumed = dict(kind="HYPOTHETICAL",rate_pct=6,spans=["1"])
        self.assertIn("6%",cpi_props(assumed,"1","Nếu lạm phát là 6% mỗi năm")[1])
        with self.assertRaises(ValueError):
            cpi_props(assumed,"1","Nếu lạm phát là 4% mỗi năm")
        record = dict(classification="verified_historical", verified=True, spans=["2"],
                      statistic="annual-average CPI growth", unit="percent", value=2.75,
                      geography="A", period="2021", comparator="2020", publication_date="2022-01-03",
                      source_name="Fixture",source_url="https://example.org/release")
        label = cpi_props(record,"2","CPI bình quân năm 2021 tăng 2,75%.")
        self.assertEqual(label[1:], ["+2,75%", "So với năm 2020", "Fixture · 03/01/2022"])
        with self.assertRaises(ValueError):
            cpi_props(record,"2","Nếu lạm phát là 4% mỗi năm")
