# Changelog

## 0.3.0

### Added
- `/resume-antigravity` and its skill resume local Antigravity CLI and desktop
  conversations in Pi. Choose a session by title, UUID, `latest`, or an exact
  conversation database path.
- Antigravity recovery reads the local SQLite indexes and JSONL logs. It
  prefers the current workspace, skips unreadable copies, and selects the
  transcript with the latest recoverable request. Handoffs default to 120
  turns and report when an index could not be read.

### Fixed
- Resume commands wait for the handoff turn in Pi print and JSON modes.
  Diagnostics go to stderr so JSON output stays parseable.
- The reader accepts references after `--` on Python 3.8 and later, including
  older argparse versions.

## 0.2.0

### Added
- `/resume-codex` resumes Codex sessions (CLI and the Codex desktop / VS Code
  app) the same way `/resume-claude` handles Claude Code: discover for the
  current cwd, pick interactively or by id/`latest`, then inject a bounded inert
  handoff. Ships with the `resume-codex` skill.
- `session_reader.py` gains a `codex` tool: `threads` index discovery in
  `~/.codex/state_<n>.sqlite` with a `sessions/` scan fallback, zstd-compressed
  rollouts (Python 3.14+ stdlib or the `zstd` binary), `compacted` replacement
  history, `thread_rolled_back` handling, and `agent_message` sub-agent mail.
- `--max-turns N` keeps the opening turns plus the most recent ones and elides
  the middle, reported as a `turns_elided` warning. `/resume-codex` passes 120.

### Changed
- The reader, `CORE.md`, and the discover/pick/handoff flow are now shared
  infrastructure (`scripts/session_reader.py`, `references/CORE.md`,
  `extensions/resume-session.ts`) instead of living inside the Claude skill.
  `extensions/resume-claude.ts` and `extensions/resume-codex.ts` only name the
  target. Installed command names, flags, and behavior are unchanged.
- Codex discovery excludes what `codex resume` also hides: non-interactive
  (`exec`) threads, sub-agent and guardian-review threads, archived threads, and
  stub rollouts that carry no `response_item`. On a real TimeHut store that turns
  122 listed threads into 40 resumable sessions, none untitled.
- Codex titles follow Codex's own label — user-assigned name, then title, then
  the opening prompt — so `show` and the picker name a session the same way.

### Fixed
- Listing a Codex store with large compressed rollouts no longer decompresses
  each `.jsonl.zst` in full to detect stub threads; a bounded head read keeps
  discovery flat (4.3s to 0.1s on a store with a 215 MB rollout).
- An unreadable or schema-incompatible `state_<n>.sqlite` now reports a
  `codex_index_unusable` warning instead of reading as an empty session store.
- `--max-turns 1` returns exactly one turn instead of two.
- A reference that starts with `-` is passed after `--`, so a typo gets a
  "no session matched" error rather than an argparse usage dump.
- The `sessions/` scan fallback reports each session's recorded cwd instead of
  the listing directory.

## 0.1.5

### UI
- The session picker is searchable: a filter input sits above the list and
  narrows it live as you type (fuzzy, matching both the title and the session
  id). `/resume-claude <words>` now opens that picker pre-filtered instead of
  failing outright, so a typo is editable rather than fatal.

### Performance
- Discovery reads a bounded head/tail window of each transcript instead of
  parsing it in full. On a 1.3 GB session store a listing went from ~6.7s to
  ~0.8s.

### Fixed
- Sessions started in a subdirectory — or in a parent directory and later moved
  into the current one — are now listed, matching `claude --resume`. Discovery
  scans the cwd's own project slug plus descendant and ancestor slugs, and keeps
  a session when any recorded cwd is inside the current directory.
- Discovery no longer silently drops a session whose transcript is larger than
  the head/tail window, or whose window holds a single oversized record.
- The content-based cwd pre-filter is gone; it dropped legitimate sessions when
  an early record carried a different cwd.

### Reader
- Failures are reported through a structured JSON error channel under `--json`
  (`ambiguous_reference` carrying candidate summaries, `reader_error`
  otherwise), so the extension routes an ambiguous reference straight to the
  picker instead of scraping the message text.
- `--max-text-chars` (default 2000) caps each recovered message's text, keeping
  a handoff payload bounded on long sessions; truncation is surfaced as a
  `message_text_truncated` warning.
- `--limit N` lists only the N most-recent sessions (default `0`, no cap).

### Removed
- Dropped the unreachable Codex and Cursor reader paths (~1150 lines). The
  package is Claude-only, matching its name and documentation.

## 0.1.4

### UI
- Session picker uses a fixed-height `SelectList` (10 visible rows) so long
  lists scroll in place instead of expanding the TUI and jumping to the bottom.

### Fixed
- Session titles now follow Claude Code's resume list: `customTitle` → `aiTitle`
  → `lastPrompt` → summary → last recoverable user text (including slash-command
  XML → `/cmd args`). Broken parent chains no longer collapse to `(untitled)`.

## 0.1.3

### Extension
- Headless runs with more than one match now print the session ids instead of
  only asking for one, so a session can be resumed by id without a picker.
- `continue` and `-c` are accepted as aliases for `latest`, matching Claude
  Code's own "continue most recent" spelling.

### Performance
- The reader runs asynchronously so a scan no longer blocks (freezes) the TUI,
  and a status line shows while sessions are read.
- Discovery no longer reads each transcript in full to reject a foreign one: the
  cwd pre-filter stops after the first few records (cwd rides on every record's
  envelope). On a large session store this cut a listing from ~10s to ~2.5s.

## 0.1.2

### Fixed
- Session discovery no longer drops a Claude session whose leaf-chain cwd
  matches the current directory when an earlier record in the transcript
  carries a different cwd (a regression from the 0.1.1 discovery pre-filter).
- The published npm tarball no longer bundles Python bytecode
  (`__pycache__/*.pyc`): `files` now lists exact paths and the test run skips
  bytecode generation.

## 0.1.1

### Performance
- Faster session listing: discovery pre-filters transcripts by cwd before the
  full parent-chain parse, instead of parsing every transcript on disk.

### Extension
- Free-text title matching mirrors the reader (lower-cased, whitespace-normalized).
- Headless runs with more than one match now ask for an explicit session id
  instead of silently resuming an arbitrary session.
- Fixed the relative-time label so sessions roll over to "days" at 24h.

### Packaging & tooling
- Ship the `NOTICE` attribution file.
- Added a standard-library unit-test suite under `tests/` plus an `npm test`
  script.
- The publish workflow runs the tests and verifies the release tag matches the
  `package.json` version.
- Narrowed dependency version ranges.
