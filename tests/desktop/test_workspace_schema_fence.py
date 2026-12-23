"""Runtime version/table consistency on real SQLite workspaces.

These are physical schema-fence fixtures, not evidence of valid task drafts
or of scientific/clinical data qualification.
"""
import hashlib
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from backend.studio import db


class WorkspaceSchemaFenceTests(unittest.TestCase):
    def _workspace(self, folder, version):
        path = Path(folder) / "studio.sqlite3"
        db.initialize(path)
        if version == 7:
            return path
        with closing(sqlite3.connect(path)) as raw:
            raw.execute("PRAGMA foreign_keys=ON")
            raw.execute(
                "INSERT INTO annotation_revisions VALUES "
                "('demo-image',1,'DRAFT','[]','test','2026-01-01')"
            )
            payload = b"{}"
            fields = (payload, hashlib.sha256(payload).hexdigest())
            for sql in db.geometry_intent_schema_statements().values():
                raw.execute(sql)
            raw.execute("INSERT INTO geometry_intent_evidence VALUES ('demo-image',1,?,?)", fields)
            if version == 9:
                for sql in db.iste_revision_schema_statements().values():
                    raw.execute(sql)
                raw.execute("INSERT INTO iste_revision_evidence VALUES ('demo-image',1,?,?)", fields)
            raw.execute(f"PRAGMA user_version={version}")
            raw.commit()
        return path

    def test_matching_versions_remain_openable(self):
        for version in (7, 8, 9):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as folder:
                path = self._workspace(folder, version)
                db.initialize(path)
                with db.transaction(path, write=True) as conn:
                    self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], version)
                    self.assertEqual(db.has_geometry_intent(conn, "demo-image"), version >= 8)
                    conn.execute(
                        "INSERT INTO desktop_jobs VALUES "
                        "('schema-fence-job','test','RUNNING','2026-01-01',NULL)"
                    )
                with db.preview_readonly_scope(), closing(db.connect(path)) as conn:
                    self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], version)
                    self.assertEqual(conn.execute("PRAGMA query_only").fetchone()[0], 1)
                db.initialize(path)
                with db.transaction(path) as conn:
                    self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], version)
                    self.assertEqual(conn.execute(
                        "SELECT state FROM desktop_jobs WHERE id='schema-fence-job'"
                    ).fetchone()[0], "INTERRUPTED_UNVERIFIED")

    def _reject_all_open_paths(self, path, message, *, wal=None):
        real_connect = sqlite3.connect
        before = path.read_bytes()
        wal_before = wal.read_bytes() if wal is not None else None

        def transaction(write):
            with db.transaction(path, write=write):
                pass

        def preview():
            with db.preview_readonly_scope(), closing(db.connect(path)):
                pass

        def direct_connect():
            with closing(db.connect(path)):
                pass

        operations = {
            "connect": direct_connect,
            "read transaction": lambda: transaction(False),
            "write transaction": lambda: transaction(True),
            "initialize": lambda: db.initialize(path),
            "preview": preview,
        }
        for name, operation in operations.items():
            with self.subTest(operation=name):
                modes = []

                def traced(*args, **kwargs):
                    modes.append((str(args[0]), kwargs.get("uri", False)))
                    return real_connect(*args, **kwargs)

                with patch.object(sqlite3, "connect", traced):
                    with self.assertRaisesRegex(ValueError, message):
                        operation()
                self.assertEqual(modes, [(path.absolute().as_uri() + "?mode=ro", True)])
                self.assertEqual(path.read_bytes(), before)
                if wal is not None:
                    self.assertEqual(wal.read_bytes(), wal_before)

    def test_downgraded_committed_schema_is_rejected_before_mutable_open(self):
        cases = [(8, target, "GEOMETRY_INTENT_SCHEMA_VERSION") for target in range(8)]
        cases += [(9, 7, "GEOMETRY_INTENT_SCHEMA_VERSION"),
                  (9, 8, "ISTE_REVISION_SCHEMA_VERSION")]
        for actual, declared, message in cases:
            with self.subTest(actual=actual, declared=declared), tempfile.TemporaryDirectory() as folder:
                path = self._workspace(folder, actual)
                with closing(sqlite3.connect(path)) as raw:
                    raw.execute(f"PRAGMA user_version={declared}")
                    raw.commit()
                self._reject_all_open_paths(path, message)

    def test_downgraded_version_in_committed_wal_is_rejected(self):
        for actual, declared, message in (
            (8, 7, "GEOMETRY_INTENT_SCHEMA_VERSION"),
            (9, 8, "ISTE_REVISION_SCHEMA_VERSION"),
        ):
            with self.subTest(actual=actual, declared=declared), tempfile.TemporaryDirectory() as folder:
                path = self._workspace(folder, actual)
                with closing(sqlite3.connect(path)) as raw:
                    self.assertEqual(raw.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
                    raw.execute("PRAGMA wal_autocheckpoint=0")
                    self.assertEqual(raw.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0], 0)
                    raw.execute(f"PRAGMA user_version={declared}")
                    raw.commit()
                    wal = path.with_name(path.name + "-wal")
                    self.assertGreater(wal.stat().st_size, 0)
                    self.assertEqual(int.from_bytes(path.read_bytes()[60:64], "big"), actual)
                    self.assertEqual(raw.execute("PRAGMA user_version").fetchone()[0], declared)
                    self._reject_all_open_paths(path, message, wal=wal)

    def test_archive_extension_preserves_geometry_families_and_attests_physical_schema(self):
        for version in (7,8,9):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as folder:
                path=self._workspace(folder,version)
                with db.transaction(path,write=True) as conn:
                    db.migrate_mock_archive_digest(conn)
                    self.assertEqual(db.workspace_schema_family(conn),version)
                db.initialize(path)
                with db.transaction(path) as conn:
                    self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0],version+3)
                with closing(sqlite3.connect(path)) as raw:
                    raw.execute(f"PRAGMA user_version={version}")
                    raw.commit()
                self._reject_all_open_paths(path,"MOCK_ARCHIVE_SCHEMA_VERSION")

    def test_archive_schema_missing_or_noop_trigger_rejects_before_mutable_open(self):
        for change in ("missing","noop"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as folder:
                path=self._workspace(folder,7)
                with db.transaction(path,write=True) as conn:
                    db.migrate_mock_archive_digest(conn)
                with closing(sqlite3.connect(path)) as raw:
                    raw.execute("DROP TRIGGER mock_submissions_archive_no_update")
                    if change=="noop":
                        raw.execute("CREATE TRIGGER mock_submissions_archive_no_update BEFORE UPDATE ON mock_submissions BEGIN SELECT 1; END")
                    raw.commit()
                self._reject_all_open_paths(path,"MOCK_ARCHIVE_SCHEMA_INCOMPLETE")
