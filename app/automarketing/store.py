"""Durable, local, single-operator campaign ledger."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import uuid


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(json_text(value).encode("utf-8")).hexdigest()


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,62}", value):
        raise ValueError("Use a 1–63 character ID of letters, digits, underscores or hyphens.")
    return value


def atomic_json(path, obj):
    atomic_text(path, json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False))


def atomic_text(path, text, *, newline=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + "." + uuid.uuid4().hex)
    try:
        tmp.write_text(text, encoding="utf-8", newline=newline)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


SCHEMA = """
CREATE TABLE IF NOT EXISTS campaign(
 id TEXT PRIMARY KEY, brief TEXT NOT NULL, brief_hash TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS release(
 campaign TEXT NOT NULL REFERENCES campaign(id), id TEXT NOT NULL, creative TEXT NOT NULL,
 spec TEXT NOT NULL, state TEXT NOT NULL, sha TEXT, manifest_sha TEXT, updated TEXT NOT NULL,
 PRIMARY KEY(campaign,id));
CREATE TABLE IF NOT EXISTS review(
 id INTEGER PRIMARY KEY, campaign TEXT NOT NULL, release TEXT NOT NULL, sha TEXT NOT NULL,
 manifest_sha TEXT NOT NULL, operator TEXT NOT NULL, decision TEXT NOT NULL, note TEXT NOT NULL, at TEXT NOT NULL,
 FOREIGN KEY(campaign,release) REFERENCES release(campaign,id));
CREATE TABLE IF NOT EXISTS render_job(
 campaign TEXT NOT NULL, release TEXT NOT NULL, state TEXT NOT NULL, worker_pid INTEGER,
 error TEXT, updated TEXT NOT NULL, PRIMARY KEY(campaign,release),
 FOREIGN KEY(campaign,release) REFERENCES release(campaign,id));
CREATE TABLE IF NOT EXISTS batch(
 campaign TEXT NOT NULL, id TEXT NOT NULL, release TEXT NOT NULL, payload_hash TEXT NOT NULL,
 policy_hash TEXT NOT NULL, policy TEXT NOT NULL, at TEXT NOT NULL,
 PRIMARY KEY(campaign,id), FOREIGN KEY(campaign,release) REFERENCES release(campaign,id));
CREATE TABLE IF NOT EXISTS destination(
 campaign TEXT NOT NULL, batch TEXT NOT NULL, dest TEXT NOT NULL, status TEXT NOT NULL,
 scheduled TEXT NOT NULL, receipt TEXT, attempts INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(campaign,batch,dest), FOREIGN KEY(campaign,batch) REFERENCES batch(campaign,id));
CREATE TABLE IF NOT EXISTS sandbox_remote(
 request_key TEXT PRIMARY KEY, receipt TEXT NOT NULL, accepted TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS measurement(
 campaign TEXT NOT NULL REFERENCES campaign(id), id TEXT NOT NULL, payload TEXT NOT NULL,
 PRIMARY KEY(campaign,id));
CREATE TABLE IF NOT EXISTS editorial_slot(
 campaign TEXT NOT NULL REFERENCES campaign(id), id TEXT NOT NULL, day TEXT NOT NULL,
 format TEXT NOT NULL, topic_key TEXT NOT NULL, copy_key TEXT NOT NULL, assignment TEXT NOT NULL,
 PRIMARY KEY(campaign,id), UNIQUE(campaign,format,topic_key), UNIQUE(campaign,format,copy_key));
CREATE TABLE IF NOT EXISTS marketing_experiment(
 campaign TEXT NOT NULL, id TEXT NOT NULL, control TEXT NOT NULL, variant TEXT NOT NULL,
 protocol TEXT NOT NULL, registered TEXT NOT NULL, PRIMARY KEY(campaign,id),
 FOREIGN KEY(campaign,control) REFERENCES release(campaign,id),
 FOREIGN KEY(campaign,variant) REFERENCES release(campaign,id));
CREATE TABLE IF NOT EXISTS presenter_delivery(
 campaign TEXT NOT NULL, slot TEXT NOT NULL, script_hash TEXT NOT NULL, operator TEXT NOT NULL,
 receipt TEXT, PRIMARY KEY(campaign,slot), FOREIGN KEY(campaign,slot) REFERENCES editorial_slot(campaign,id));
CREATE TABLE IF NOT EXISTS ad_reservation(
 campaign TEXT NOT NULL REFERENCES campaign(id), id TEXT NOT NULL, period TEXT NOT NULL,
 amount INTEGER NOT NULL, payload_hash TEXT NOT NULL, state TEXT NOT NULL, PRIMARY KEY(campaign,id));
CREATE TABLE IF NOT EXISTS ad_entry(
 campaign TEXT NOT NULL REFERENCES campaign(id), id TEXT NOT NULL, draft TEXT NOT NULL, day TEXT NOT NULL,
 destination TEXT NOT NULL, delta INTEGER NOT NULL, amount INTEGER NOT NULL, fingerprint TEXT NOT NULL,
 PRIMARY KEY(campaign,id));
CREATE TABLE IF NOT EXISTS ad_pause(campaign TEXT PRIMARY KEY REFERENCES campaign(id));
CREATE TABLE IF NOT EXISTS event(
 seq INTEGER PRIMARY KEY, campaign TEXT NOT NULL REFERENCES campaign(id), at TEXT NOT NULL,
 kind TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cost(
 seq INTEGER PRIMARY KEY, campaign TEXT NOT NULL REFERENCES campaign(id), operation TEXT NOT NULL,
 estimate_vnd INTEGER, reserved_vnd INTEGER, actual_vnd INTEGER, seconds REAL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stopped_policy(hash TEXT PRIMARY KEY, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS autocheck_run(
 id INTEGER PRIMARY KEY, campaign TEXT NOT NULL, release TEXT NOT NULL, fingerprint TEXT NOT NULL,
 report TEXT NOT NULL, at TEXT NOT NULL, FOREIGN KEY(campaign,release) REFERENCES release(campaign,id));
CREATE INDEX IF NOT EXISTS autocheck_latest ON autocheck_run(campaign,release,id DESC);
CREATE TABLE IF NOT EXISTS provider_receipt(
 campaign TEXT NOT NULL, release TEXT NOT NULL, dest TEXT NOT NULL, provider_id TEXT NOT NULL UNIQUE,
 payload TEXT NOT NULL, PRIMARY KEY(campaign,release,dest),
 FOREIGN KEY(campaign,release) REFERENCES release(campaign,id));
"""


class Store:
    def __init__(self, root, *, readonly=False):
        self.root = Path(root).resolve()
        database = self.root / "marketing.sqlite"
        if readonly:
            self.db = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=20, isolation_level=None)
        else:
            self.root.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(database, timeout=20, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        if readonly:
            self.db.execute("PRAGMA query_only=ON")
        else:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    @contextmanager
    def tx(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def event(self, campaign, kind, body):
        self.db.execute("INSERT INTO event(campaign,at,kind,payload) VALUES(?,?,?,?)",
                        (campaign, utc(), kind, json_text(body)))

    def automatic_parents(self, cid, rid):
        """Return the chain of team-made corrections, stopping at the requested release."""
        parents = []
        while True:
            row = self.db.execute(
                "SELECT json_extract(payload,'$.parent') FROM event WHERE campaign=? "
                "AND kind='team.auto_repaired' AND json_extract(payload,'$.version')=? ORDER BY seq DESC LIMIT 1",
                (cid, rid),
            ).fetchone()
            if not row:
                return parents
            rid = row[0]
            if rid in parents:
                raise ValueError("Invalid automatic repair history.")
            parents.append(rid)

    def held_version(self, cid, rid):
        for version in [rid, *self.automatic_parents(cid, rid)]:
            if self.release(cid, version)["state"] == "CHANGES_REQUESTED":
                return version
        return None

    def campaign(self, cid):
        row = self.db.execute("SELECT * FROM campaign WHERE id=?", (identifier(cid),)).fetchone()
        if not row:
            raise ValueError("Campaign is unknown.")
        return json.loads(row["brief"])

    def editorial_brief(self, cid, slot=None):
        """Resolve approved creative inputs while keeping the campaign's business and permission settings."""
        brief = self.campaign(cid)
        if not slot:
            return brief
        row = self.db.execute("SELECT assignment FROM editorial_slot WHERE campaign=? AND id=?",
                              (cid, identifier(slot))).fetchone()
        if row is None:
            raise ValueError("This editorial slot has no selected topic.")
        assignment = json.loads(row[0])
        content = assignment["content"]
        for key in ("topic", "angles", "scenes", "post_copy", "sources"):
            brief[key] = content[key]
        if not set(assignment["destinations"]) <= set(brief["destinations"]):
            raise ValueError("A weekly destination is outside the campaign.")
        brief["destinations"] = assignment["destinations"]
        brief["creative_id"] = "weekly-" + slot
        if "presenter" in assignment:
            brief["presenter"] = assignment["presenter"]
        return brief

    def release(self, cid, rid):
        row = self.db.execute("SELECT * FROM release WHERE campaign=? AND id=?",
                              (identifier(cid), identifier(rid))).fetchone()
        if not row:
            raise ValueError("Creative version is unknown.")
        return row

    def folder(self, cid, rid=None):
        path = self.root / "campaigns" / identifier(cid)
        return path if rid is None else path / "versions" / identifier(rid)
