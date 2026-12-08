---
name: resume-antigravity
description: >
  Resume or continue work from a Google Antigravity app or CLI session in Pi.
  Use when the user switched from Antigravity or names an Antigravity session
  by description, conversation database path, or native ID. Prefer the
  /resume-antigravity command when available.
---

Set `TOOL=antigravity`. Set `PACKAGE_ROOT` to the package root (the directory
that contains `scripts/session_reader.py` and `references/CORE.md`), which is
this skill directory's parent's parent.

Read and follow `references/CORE.md` at `${PACKAGE_ROOT}/references/CORE.md`,
using any text after this skill block as the optional session reference
(`latest` when empty).

When the `/resume-antigravity` extension command is available, prefer it: it
runs the reader and injects inert session JSON directly.
