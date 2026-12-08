"""Regression tests for Antigravity log freshness and streaming."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from test_antigravity_reader import PROJECT_ROOT, _assistant, _user, sr


class AntigravityLogTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory(prefix=".antigravity-log-test-", dir=PROJECT_ROOT)
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.database = root / "conversations" / "test.db"
        self.logs = root / "brain" / self.database.stem / ".system_generated" / "logs"
        self.logs.mkdir(parents=True)

    def _write(self, name: str, *records: dict) -> None:
        (self.logs / name).write_text(
            "".join(json.dumps(record) + "\n" for record in records), encoding="utf-8"
        )

    def _read(self, max_turns: int = 120) -> dict:
        return sr.read_antigravity_session({"path": str(self.database)}, max_turns=max_turns)

    def test_balanced_log_can_have_a_newer_request_at_a_lower_step_index(self) -> None:
        self._write(
            "transcript_full.jsonl",
            dict(_user("Older request"), step_index=9, created_at="2026-11-01T09:00:00Z"),
            _assistant("Obsolete work"),
        )
        self._write(
            "transcript.jsonl",
            dict(_user("Request after rewind"), step_index=3, created_at="2026-11-01T10:00:00Z"),
            _assistant("Current work"),
        )

        result = self._read()

        self.assertEqual(result["last_user_request"], "Request after rewind")
        self.assertEqual(result["last_assistant_action"], "Current work")
        self.assertIn("antigravity_transcript_newer", {item["code"] for item in result["warnings"]})

        read_log = sr._read_antigravity_log

        def log_disappears(path: Path, *args: object) -> dict:
            if path.name == "transcript.jsonl":
                raise sr.ReaderError("Balanced log disappeared.")
            return read_log(path, *args)

        with mock.patch.object(sr, "_read_antigravity_log", side_effect=log_disappears):
            fallback = self._read()

        self.assertEqual(fallback["last_user_request"], "Older request")
        self.assertEqual(
            {item["code"] for item in fallback["warnings"]}, {"antigravity_transcript_fallback"}
        )

    def test_full_log_wins_when_both_logs_end_at_the_same_request(self) -> None:
        latest = {"step_index": 9, "created_at": "2026-11-01T10:00:00Z"}
        self._write("transcript_full.jsonl", dict(_user("Full request text"), **latest))
        self._write(
            "transcript.jsonl",
            dict(_user("Earlier request"), step_index=1, created_at="2026-11-01T09:00:00Z"),
            dict(_user("Shortened text"), **latest),
        )

        self.assertEqual(self._read()["last_user_request"], "Full request text")

    def test_oversized_record_is_skipped_and_stream_keeps_its_newest_turn(self) -> None:
        self._write(
            "transcript_full.jsonl",
            _user("Initial request"),
            _user("Oversized " * 100),
            _user("Last request"),
            _assistant("Last action"),
        )
        with mock.patch.object(sr, "_ANTIGRAVITY_MAX_RECORD_CHARS", 256):
            result = self._read(max_turns=1)

        self.assertEqual([turn["text"] for turn in result["turns"]], ["Last action"])
        self.assertEqual(result["last_user_request"], "Last request")
        self.assertEqual(
            {warning["code"] for warning in result["warnings"]},
            {"antigravity_records_oversized", "turns_elided"},
        )
