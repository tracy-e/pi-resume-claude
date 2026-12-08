"""Regression tests for recovering an Antigravity index without shared memory."""

from __future__ import annotations

import shutil
import sqlite3
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
import session_reader as sr  # noqa: E402


class AntigravityIndexTests(unittest.TestCase):
    def _index_without_shm(self, folder: Path) -> tuple[Path, Path]:
        live = folder / "live.db"
        index = folder / "conversation_summaries.db"
        wal = index.with_name(index.name + "-wal")
        with closing(sqlite3.connect(live)) as database:
            database.execute("PRAGMA journal_mode=WAL")
            database.execute("PRAGMA wal_autocheckpoint=0")
            database.execute("""CREATE TABLE conversation_summaries (
                conversation_id TEXT, title TEXT, preview TEXT, workspace_uris TEXT,
                last_modified_time TEXT, nesting_depth INTEGER, step_count INTEGER
            )""")
            database.execute("""INSERT INTO conversation_summaries VALUES (
                'id', 'WAL-only row', '', '[]', '2026-01-01', 0, 1
            )""")
            database.commit()
            shutil.copyfile(live, index)
            shutil.copyfile(live.with_name(live.name + "-wal"), wal)
        return index, wal

    def test_reads_wal_without_creating_shm_or_changing_source(self):
        with TemporaryDirectory(dir=PROJECT_ROOT) as directory:
            root = Path(directory)
            index, wal = self._index_without_shm(root)
            files = index.read_bytes(), wal.read_bytes()
            shm = index.with_name(index.name + "-shm")
            self.assertFalse(shm.exists())

            rows = sr._antigravity_index_rows(root, None)

            self.assertEqual([row["title"] for row in rows], ["WAL-only row"])
            self.assertFalse(shm.exists())
            self.assertEqual((index.read_bytes(), wal.read_bytes()), files)

    def test_rejects_snapshot_if_wal_changes_during_each_copy(self):
        with TemporaryDirectory(dir=PROJECT_ROOT) as directory:
            root = Path(directory)
            _, wal = self._index_without_shm(root)
            copy_file = shutil.copyfile

            def copy_and_change_wal(source, destination):
                copy_file(source, destination)
                if source == wal:
                    with wal.open("ab") as stream:
                        stream.write(b"\0")

            with mock.patch.object(sr.shutil, "copyfile", side_effect=copy_and_change_wal):
                with self.assertRaisesRegex(sqlite3.OperationalError, "changed while copying its WAL"):
                    sr._antigravity_index_rows(root, None)
