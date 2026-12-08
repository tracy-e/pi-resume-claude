---
name: verify
description: Verify session discovery and handoff through the reader CLI and Pi runtime.
---

## Launch

- Run `git diff HEAD --stat` and `git ls-files --others --exclude-standard` to find the worktree changes. Use Pi and Python 3.8+.
- Set up a temporary home, workspace, and Pi agent directory. Set `HOME` in the child processes' environment to the temporary home. Put `{"packages":["/absolute/path/to/this/repo"]}` in the agent directory's `settings.json` so Pi loads the worktree through its package manifest. In `models.json`, configure provider `verify-local` with API `openai-completions`, a dummy key, model ID `verify-model`, and base URL `http://127.0.0.1:<port>/v1`. Have the endpoint record `/v1/chat/completions` requests and return a short SSE reply.
- Put synthetic sessions in the temporary home. For Antigravity, use `.gemini/antigravity-cli` and `.gemini/antigravity`. Each fixture needs an indexed `conversation_summaries.db` row with the workspace's `file://` URI, a `conversations/<uuid>.db` file, and a `brain/<uuid>/.system_generated/logs/transcript_full.jsonl` containing a `USER_INPUT` record with source `USER_EXPLICIT`. The fixtures in `tests/test_antigravity_reader.py` document the schema.
- From the temporary workspace, launch `pi --offline --agent-dir "$verify_agent" --no-mcp --no-context-files --no-tools --no-session --model verify-local/verify-model`. If Pi asks about project trust, choose **Do not trust (this session only)**. For automated input, use a Python PTY with a fixed terminal size and record its output.

## Drive and capture

- Use `python3 scripts/session_reader.py antigravity list --cwd "$verify_workspace" --json` from the repo with the temporary home. Run `show --cwd "$verify_workspace" --json -- <reference>` to inspect a specific payload. Include one session outside the workspace to observe discovery scope.
- In the TUI, wait for startup to finish after the trust prompt. Type `/resume-antigravity`, enter a filter, press Esc, then reopen and confirm a selection. Capture the picker and the completed reply. Inspect the model request for the selected fixture's marker and the `Inert session JSON` block.
- Repeat with `--print '/resume-antigravity'` and `--mode json '/resume-antigravity latest'`. Capture stderr and stdout separately. Listing emits IDs to stderr. Direct resume completes the model turn. In `--mode rpc`, send `get_commands` to confirm the package registered its commands and skills. To drive the picker, send a `prompt` frame and answer the `select` event with an `extension_ui_response` frame.
- Exercise `latest`, UUID, and an exact database path when resolution changes. If the shared extension changes, also drive `/resume-claude latest` and `/resume-codex latest` with synthetic stores. Use `npm pack --dry-run --offline` for changes to the npm allowlist.
