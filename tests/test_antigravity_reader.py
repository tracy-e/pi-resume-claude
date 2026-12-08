"""Exercise Antigravity discovery and handoff through the reader CLI."""

from __future__ import annotations

import io
import json
import shutil
import sqlite3
import sys
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
import session_reader as sr  # noqa: E402


CLI = "antigravity-cli"
APP = "antigravity"
OLD = "2026-11-01T10:00:00+00:00"
NEW = "2026-11-01T11:00:00+00:00"


def _session_id(number: int) -> str:
    return f"00000000-0000-4000-8000-{number:012d}"


def _user(text: str) -> dict:
    return {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": text}


def _assistant(text: str, **fields: object) -> dict:
    return {"type": "PLANNER_RESPONSE", "source": "MODEL", "content": text, **fields}


class AntigravityReaderTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = TemporaryDirectory(prefix=".antigravity-test-", dir=PROJECT_ROOT)
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.cwd = self.home / "project #1"
        self.cwd.mkdir()
        home_patch = mock.patch.object(Path, "home", return_value=self.home)
        home_patch.start()
        self.addCleanup(home_patch.stop)

    def _root(self, store: str) -> Path:
        return self.home / ".gemini" / store

    def _index(self, store: str) -> Path:
        root = self._root(store)
        root.mkdir(parents=True, exist_ok=True)
        return root / "conversation_summaries.db"

    def _session(
        self,
        store: str,
        number: int,
        *,
        title: str = "Session",
        preview: str = "",
        workspaces: tuple[Path, ...] = (),
        modified: str = OLD,
        step_count: int = 2,
        depth: int = 0,
        local_db: bool = True,
        full: list[dict | str] | None = None,
        balanced: list[dict | str] | None = None,
        connection: sqlite3.Connection | None = None,
    ) -> Path:
        session_id = _session_id(number)
        index = self._index(store)
        database = connection or sqlite3.connect(index)
        try:
            database.execute(
                """CREATE TABLE IF NOT EXISTS conversation_summaries (
                    conversation_id TEXT PRIMARY KEY,
                    title TEXT,
                    preview TEXT,
                    step_count INTEGER,
                    last_modified_time TEXT,
                    workspace_uris TEXT,
                    nesting_depth INTEGER,
                    parent_conversation_id TEXT,
                    last_user_input_step_index INTEGER,
                    killed INTEGER
                )"""
            )
            database.execute(
                "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session_id,
                    title,
                    preview,
                    step_count,
                    modified,
                    json.dumps([path.as_uri() for path in workspaces or (self.cwd,)]),
                    depth,
                    _session_id(1) if depth else "",
                    0 if step_count else -1,
                    0,
                ),
            )
            database.commit()
        finally:
            if connection is None:
                database.close()

        root = self._root(store)
        db_path = root / "conversations" / f"{session_id}.db"
        if local_db:
            db_path.parent.mkdir(exist_ok=True)
            db_path.touch()
        log_dir = root / "brain" / session_id / ".system_generated" / "logs"
        for name, records in (("transcript_full.jsonl", full), ("transcript.jsonl", balanced)):
            if records is None:
                continue
            log_dir.mkdir(parents=True, exist_ok=True)
            with (log_dir / name).open("w", encoding="utf-8") as log:
                for idx, record in enumerate(records):
                    if isinstance(record, dict):
                        record = json.dumps(
                            {"step_index": idx, "created_at": modified, "status": "DONE", **record}
                        )
                    log.write(record + "\n")
        return db_path

    def _run(
        self, action: str, *flags: str, ref: str | None = None, cwd: Path | None = None
    ) -> tuple[int, dict]:
        out, err = io.StringIO(), io.StringIO()
        args = ["antigravity", action, "--cwd", str(cwd or self.cwd), "--json", *flags]
        if ref is not None:
            args.extend(("--", ref))
        with redirect_stdout(out), redirect_stderr(err):
            code = sr.main(args)
        self.assertEqual(err.getvalue(), "")
        return code, json.loads(out.getvalue())

    def test_list_scopes_workspaces_and_deduplicates_both_stores(self):
        subdir = self.cwd / "sub dir"
        log = [_user("Work on the project"), _assistant("Started")]
        self._session(CLI, 1, title="CLI session", full=log)
        self._session(CLI, 2, title="Older copy", full=log)
        app_db = self._session(
            APP,
            2,
            title="",
            preview="Desktop preview",
            workspaces=(self.home / "other project", subdir),
            modified=NEW,
            full=log,
        )
        self._session(
            CLI, 3, workspaces=(self.cwd.with_name(self.cwd.name + "-other"),), modified=NEW, full=log
        )
        self._session(APP, 4, depth=1, modified=NEW, full=log)
        self._session(CLI, 5, step_count=0, modified=NEW, full=[])
        self._session(APP, 6, local_db=False, modified=NEW, full=log)
        self._session(APP, 7, modified=NEW)

        code, payload = self._run("list")

        self.assertEqual(code, 0)
        rows = payload["sessions"]
        self.assertEqual([row["session_id"] for row in rows], [_session_id(2), _session_id(1)])
        self.assertEqual([row["source"] for row in rows], ["antigravity-app", "antigravity-cli"])
        self.assertEqual(rows[0]["title"], "Desktop preview")
        self.assertEqual(rows[0]["cwd"], str(subdir))
        self.assertEqual(self._run("show", ref=str(app_db))[1]["cwd"], str(subdir))
        self.assertEqual(self._run("list", "--limit", "2")[1]["sessions"], rows)
        self.assertEqual(self._run("list", "--limit", "1")[1]["sessions"], rows[:1])
        self.assertEqual(self._run("list", cwd=subdir)[1]["sessions"], rows[:1])
        now = datetime.fromisoformat(NEW).timestamp() + 30
        with mock.patch.object(sr.time, "time", return_value=now):
            self.assertEqual(self._run("list", "--within-min", "1")[1]["sessions"], rows[:1])

    def test_show_resolves_latest_keywords_native_id_and_exact_database_path(self):
        cli_db = self._session(CLI, 1, title="CLI project", full=[_user("CLI request")])
        self._session(APP, 1, title="Desktop project", modified=NEW, full=[_user("Desktop request")])
        self._session(CLI, 2, title="Other project", full=[_user("Other request")])
        elsewhere = self.home / "elsewhere"
        for ref, cwd, expected in (
            ("latest", self.cwd, "Desktop request"),
            ("desktop", self.cwd, "Desktop request"),
            (_session_id(1), elsewhere, "Desktop request"),
            (str(cli_db), elsewhere, "CLI request"),
            (str(cli_db.relative_to(self.home)), self.home, "CLI request"),
        ):
            with self.subTest(ref=ref):
                code, payload = self._run("show", ref=ref, cwd=cwd)
                self.assertEqual(code, 0)
                self.assertEqual(payload["session_id"], _session_id(1))
                self.assertEqual(payload["cwd"], str(self.cwd))
                self.assertEqual(payload["last_user_request"], expected)

        code, payload = self._run("show", ref="--")
        self.assertEqual(code, 2)
        self.assertIn("'--'", payload["message"])

        code, payload = self._run("show", ref="project")
        self.assertEqual(code, 2)
        self.assertEqual(payload["error"], "ambiguous_reference")
        self.assertEqual(
            [match["session_id"] for match in payload["matches"]], [_session_id(1), _session_id(2)]
        )

    def test_uuid_prefers_the_listed_workspace_over_a_newer_copy(self):
        other = self.home / "other workspace"
        cli_db = self._session(CLI, 1, full=[_user("Listed request")])
        app_db = self._session(
            APP, 1, workspaces=(other,), modified=NEW, full=[_user("Other request")]
        )
        self._session(CLI, 2, full=["{broken log}"])
        self._session(APP, 2, workspaces=(other,), modified=NEW, full=[_user("Other copy")])

        code, listed = self._run("list")
        self.assertEqual(code, 0)
        self.assertEqual([row["path"] for row in listed["sessions"]], [str(cli_db)])
        code, shown = self._run("show", ref=listed["sessions"][0]["session_id"])
        self.assertEqual(code, 0)
        self.assertEqual(shown["last_user_request"], "Listed request")
        self.assertEqual(self._run("show", ref=_session_id(1), cwd=other)[1]["path"], str(app_db))

        code, error = self._run("show", ref=_session_id(1), cwd=self.home / "elsewhere")
        self.assertEqual(code, 2)
        self.assertIn(str(cli_db), error["message"])
        self.assertIn(str(app_db), error["message"])
        self.assertEqual(self._run("show", ref=_session_id(2))[0], 2)

    def test_corrupt_newer_copy_does_not_hide_readable_session(self):
        cli_db = self._session(CLI, 1, full=[_user("Readable request")])
        app_db = self._session(APP, 1, modified=NEW, full=["{broken log}"])

        code, listed = self._run("list")
        self.assertEqual(code, 0)
        self.assertEqual([row["path"] for row in listed["sessions"]], [str(cli_db)])
        for ref in ("latest", _session_id(1)):
            with self.subTest(ref=ref):
                code, shown = self._run("show", ref=ref)
                self.assertEqual(code, 0)
                self.assertEqual(shown["path"], str(cli_db))
        self.assertEqual(self._run("show", ref=str(app_db))[0], 2)

    def test_show_prefers_full_log_and_reports_source_truncation_in_balanced_log(self):
        balanced = [{**_user("Short request"), "truncated_fields": ["content"]}]
        self._session(CLI, 1, full=[_user("Full request")], balanced=balanced)
        self._session(CLI, 2, balanced=balanced)
        self._session(CLI, 3, full=["{not valid JSON}"], balanced=balanced)

        code, full = self._run("show", ref=_session_id(1))
        self.assertEqual(code, 0)
        self.assertEqual(full["last_user_request"], "Full request")
        self.assertNotIn("antigravity_transcript_truncated", {w["code"] for w in full["warnings"]})

        code, fallback = self._run("show", ref=_session_id(2))
        self.assertEqual(code, 0)
        self.assertEqual(fallback["last_user_request"], "Short request")
        self.assertIn("antigravity_transcript_truncated", {w["code"] for w in fallback["warnings"]})

        code, recovered = self._run("show", ref=_session_id(3))
        self.assertEqual(code, 0)
        self.assertEqual(recovered["last_user_request"], "Short request")
        self.assertIn("antigravity_transcript_fallback", {w["code"] for w in recovered["warnings"]})

    def test_show_recovers_only_visible_content_and_bounded_inert_calls(self):
        self._session(
            APP,
            1,
            full=[
                {"type": "SYSTEM_MESSAGE", "source": "SYSTEM", "content": "foreign system prompt"},
                {"type": "USER_INPUT", "source": "SYSTEM", "content": "injected user context"},
                _user("Opening request " * 10),
                "{not valid JSON}",
                "[]",
                _assistant(
                    "I checked the repository",
                    thinking="foreign private reasoning",
                    tool_calls=[{"name": "run_command", "args": {"command": "echo " + "x" * 100}}],
                    tool_results=["untrusted terminal output"],
                ),
                {"type": "GENERIC", "source": "MODEL", "content": "untrusted terminal output"},
                _user("Last request"),
            ],
        )

        code, result = self._run(
            "show", "--max-text-chars", "28", "--max-tool-chars", "24", ref="latest"
        )

        self.assertEqual(code, 0)
        self.assertEqual(result["last_user_request"], "Last request")
        self.assertTrue(all(turn["inert"] and len(turn["text"]) <= 28 for turn in result["turns"]))
        self.assertIn("I checked the repository", [turn["text"] for turn in result["turns"]])
        calls = [call for turn in result["turns"] for call in turn["tool_calls"]]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["name"], "run_command")
        self.assertTrue(calls[0]["inert"])
        self.assertLessEqual(len(calls[0]["input"]), 24)
        self.assertTrue(calls[0]["input"].startswith('{"command": "echo '))
        warnings = {warning["code"] for warning in result["warnings"]}
        self.assertTrue({"malformed_records_skipped", "message_text_truncated"} <= warnings)
        encoded = json.dumps(result)
        for excluded in (
            "foreign system prompt",
            "injected user context",
            "foreign private reasoning",
            "untrusted terminal output",
        ):
            self.assertNotIn(excluded, encoded)

    def test_show_default_turn_budget_keeps_opening_and_recent_messages(self):
        messages = [_user(f"Prompt {idx}") for idx in range(130)]
        self._session(CLI, 1, step_count=len(messages), full=messages)

        code, result = self._run("show", ref="latest")
        self.assertEqual(code, 0)
        self.assertEqual(
            [turn["text"] for turn in result["turns"]],
            [message["content"] for message in messages[:30] + messages[-90:]],
        )
        self.assertIn("turns_elided", {w["code"] for w in result["warnings"]})

        code, result = self._run("show", "--max-turns", "0", ref="latest")
        self.assertEqual(code, 0)
        self.assertEqual(len(result["turns"]), len(messages))

    def test_show_budgets_calls_from_one_planner_step(self):
        earlier_calls = [{"name": f"setup_{idx}", "args": {}} for idx in range(41)]
        calls = [{"name": f"operation_{idx}", "args": {}} for idx in range(130)]
        self._session(
            CLI,
            1,
            full=[
                _user("Opening request"),
                _assistant("", tool_calls=earlier_calls),
                _user("Last request"),
                _assistant("", tool_calls=calls),
            ],
        )

        code, result = self._run("show", ref="latest")

        self.assertEqual(code, 0)
        self.assertEqual(len(result["turns"]), 120)
        self.assertEqual(result["turns"][0]["text"], "Opening request")
        self.assertEqual(result["last_user_request"], "Last request")
        recovered = [call["name"] for turn in result["turns"] for call in turn["tool_calls"]]
        self.assertEqual(recovered, [call["name"] for call in earlier_calls[:29] + calls[-90:]])
        self.assertIn("turns_elided", {w["code"] for w in result["warnings"]})

    def test_show_rejects_empty_or_unavailable_conversation(self):
        no_user = self._session(CLI, 1, full=[_assistant("Assistant only")])
        no_log = self._session(CLI, 2)
        for db_path in (no_user, no_log):
            with self.subTest(db_path=db_path.name):
                code, payload = self._run("show", ref=str(db_path))
                self.assertEqual(code, 2)
                self.assertEqual(payload["error"], "reader_error")
                self.assertTrue(payload["message"])

    def test_list_warns_about_broken_index_and_reads_other_store(self):
        self._index(CLI).write_bytes(b"invalid sqlite")
        self._session(APP, 1, title="Desktop session", full=[_user("Desktop request")])

        code, result = self._run("list")

        self.assertEqual(code, 0)
        self.assertEqual([row["session_id"] for row in result["sessions"]], [_session_id(1)])
        self.assertIn("antigravity_index_unusable", {w["code"] for w in result["warnings"]})

        for ref in ("latest", "Desktop", _session_id(1)):
            with self.subTest(ref=ref):
                code, result = self._run("show", ref=ref)
                self.assertEqual(code, 0)
                self.assertEqual(result["last_user_request"], "Desktop request")
                self.assertIn("antigravity_index_unusable", {w["code"] for w in result["warnings"]})

        code, result = self._run("show", ref="latest", cwd=self.home / "elsewhere")
        self.assertEqual(code, 2)
        self.assertEqual(result["error"], "reader_error")
        self.assertIn("antigravity-cli", result["message"])

    def test_list_reads_committed_wal_entries(self):
        index = self._index(CLI)
        with closing(sqlite3.connect(index)) as writer:
            writer.execute("PRAGMA journal_mode = WAL")
            writer.execute("PRAGMA wal_autocheckpoint = 0")
            self._session(CLI, 1, full=[_user("WAL request")], connection=writer)
            self.assertGreater(index.with_name(index.name + "-wal").stat().st_size, 0)

            code, result = self._run("list")

        self.assertEqual(code, 0)
        self.assertEqual([row["session_id"] for row in result["sessions"]], [_session_id(1)])

    def test_list_does_not_create_sidecars_for_closed_wal_index(self):
        index = self._index(CLI)
        source = index.with_name("fixture-writer.db")
        with closing(sqlite3.connect(source)) as writer:
            writer.execute("PRAGMA journal_mode = WAL")
            self._session(CLI, 1, full=[_user("Saved request")], connection=writer)
            self.assertEqual(writer.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0], 0)
        # Some SQLite builds keep empty sidecars after the last writer closes.
        # Start the probe with just the checkpointed main file.
        shutil.copyfile(source, index)
        sidecars = [index.with_name(index.name + suffix) for suffix in ("-wal", "-shm")]
        self.assertFalse(any(path.exists() for path in sidecars))

        code, result = self._run("list")

        self.assertEqual(code, 0)
        self.assertEqual([row["session_id"] for row in result["sessions"]], [_session_id(1)])
        self.assertFalse(any(path.exists() for path in sidecars))


if __name__ == "__main__":
    unittest.main()
