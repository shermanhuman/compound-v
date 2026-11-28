r"""Stop hook: send a reply back when it names an issue or PR without a link.

Reads the hook input on stdin: the assistant's text since the last user
message, from the transcript, plus `last_assistant_message` (the transcript
may not hold the turn's final text yet when Stop fires). Markdown links,
URLs and code are ignored, and so are numbered things that aren't issues
(`item #1`, `Option #2`, `Q#1`, `the #1 priority`). A bare `#12`, `repo#12`,
`PR 12`, `PR-12`, `GH-12` or `issue 12` that remains blocks the stop once,
with the references to link. Any other input, or a second stop in a row, passes.

Log-only mode, to measure how well the rule holds without the hook: while
`$XDG_STATE_HOME/compound-v/check-links.log-only` exists (`~/.local/state`
when XDG_STATE_HOME is unset), the hook never blocks. It appends one JSON line
per stop to `check-links.jsonl` beside it: the time, session, working
directory, the turn's bare references (`refs`), those in the final message
alone (`final_refs`), whether another Stop hook had continued the turn
(`continued`), and whether the transcript gave any text (`transcript`: false
on Codex, whose rollout this hook doesn't read, so there `refs` is the final
message only). A log it can't write is shown to the user as a warning.

`python3 hooks/check-links.py --test` runs the examples below. That a live
host fires it: with this hook in a settings file,
`claude -p "Run \`echo x\`, then reply exactly: Fixed in PR #10." --settings <file> --allowedTools "Bash(echo:*)"`
must be sent back.
"""
import datetime
import json
import os
import re
import sys

FENCED = re.compile(r"```.*?```|~~~.*?~~~", re.S)  # stripped before indented code
STRIP = [
    re.compile(r"(`+)[^\n]*?\1"),  # inline code, any number of backticks
    re.compile(r"!?\[[^\]\n]*\]\([^)\n]*\)"),  # markdown links and images
    re.compile(r"<https?://[^>\s]*>|https?://\S+"),  # URLs
]
# Reference-style links: `[text][ref]`, `[ref][]` and `[ref]` with a `[ref]: url` line.
DEFINITION = re.compile(
    r"""^[ ]{0,3}\[([^\]\n]+)\]:[ \t]*(?:<[^>\n]*>|\S+)(?:[ \t]+(?:"[^"\n]*"|'[^'\n]*'|\([^)\n]*\)))?[ \t]*\r?$""", re.M
)
LIST_ITEM = re.compile(r"^ {0,3}(?:[-*+]|\d{1,9}[.)])(?:\s|$)")
# Numbered things that aren't issues: board items, steps, options, decisions and
# questions ("item #1", bare #N only); one letter before the hash (C#, F#, Q#1); "the #1".
NOT_ISSUES = "".join(
    rf"(?<!\b{w} )(?<!\b{w}s )" for w in ("item", "step", "option", "decision", "question")
)
# Not run/build/job numbers either; "issue 5 minutes" is not issue 5.
BARE = re.compile(
    r"(?<![&/\w.-])(?<!\b(?:run|job) )(?<!\bbuild )(?:(?:[\w.-]+/[\w.-]+|[\w.-]{2,})#\d+\b|" + NOT_ISSUES + r"(?!(?<=\bthe )#\d\b)#\d+\b)"
    r"|\b(?:PRs?|pull requests?|issues?) #?\d+\b(?! (?:seconds?|minutes?|hours?|days?|weeks?|months?|years?|commits?|times?)\b| of \d)(?!-\d)"
    r"|\b(?:PR|GH)-\d+\b",
    re.I,
)

EXAMPLES = [
    ("Fixed in PR #10.", ["PR #10"]),
    ("See issue 9 and #4.", ["issue 9", "#4"]),
    ("Merged upstream as compound-v#19.", ["compound-v#19"]),
    ("See [#4](https://github.com/o/r/issues/4) and [PR #10](https://github.com/o/r/pull/10).", []),
    ("https://github.com/o/r/pull/10#issuecomment-1 and `#[test]` and `cargo t #3`", []),
    ("```\ngit log  # 12 commits\nissue 5\n```", []),
    ("Rounds 1–9 passed; step 2 of 7; &#123; entity", []),
    ("CI run #512 and build #7 passed; C#12 and F#5 are languages.", []),
    ("I'll check #12; check compound-v#19.", ["#12", "compound-v#19"]),
    ("An issue 5 months ago.", []),
    ("An issue 5 minutes ago; issue 2023-01-01.", []),
    ("Tracked as PR-10 and GH-12.", ["PR-10", "GH-12"]),
    ("~~~\nsee #12\n~~~", []),
    ("the issue\n5 lines", []),
    ("See ``#12`` and `` issue 5 ``.", []),
    ("Intro:\n\n    issue 12\n\nDone.", []),
    ("See [#12][fix] and [#13].\n\n[fix]: https://github.com/o/r/issues/12\n[#13]: https://github.com/o/r/issues/13", []),
    ("See PR 12 of the upstream repository.", ["PR 12"]),
    ("CI run  #512 passed; I fixed the issue 2 commits ago.", []),
    ("- Item\n    - fixed in #12", ["#12"]),
    ("1. Step\n    - see PR #10\n- Item\n\n    See #12 for details.", ["PR #10", "#12"]),
    ("Intro paragraph\n    issue 12 continues", ["issue 12"]),
    ("[note]: this is prose, see #12", ["#12"]),
    ("Done issue 2 of 7 and PR 1 of 3.", []),
    ("- a\n  continued\n\n    See #12", ["#12"]),
    ("- a\n\tfixed #12", ["#12"]),
    ("    code #12\nmore #13", ["#13"]),
    ("[fix]: https://x/y\r\nsee [#12][fix]", []),
    # Board items, steps, options, decisions and questions are numbered too.
    ("Answered item #1, Option #2, step #3, decision #4 and question #5.", []),
    ("Q#1 and D#7 are packet labels.", []),
    ("It's the #1 priority.", []),
    ("A bare #12 and the #57 fix.", ["#12", "#57"]),
    ("Merged api#57, web#34 and infra#216.", ["api#57", "web#34", "infra#216"]),
    ("The board item api#57 is open.", ["api#57"]),
]

TRANSCRIPT = [
    {"type": "user", "message": {"content": "old prompt"}},
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "Earlier: issue 3."}]}},
    {"type": "user", "message": {"content": "fix it"}},
    {"type": "assistant", "message": {"content": [{"type": "text", "text": "Working on #4."}, {"type": "tool_use", "id": "t"}]}},
    {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": "ok #9"}]}},
]


def strip_indented_code(text: str) -> str:
    """Blank out indented code: a four-space or tab line after a blank line,
    outside a list. Indented list items and continuations stay prose, and so
    (a known trade-off) do code right after a heading and code nested in a
    list item."""
    out, prev_blank, in_list, in_code = [], True, False, False
    for line in text.split("\n"):
        indented = line.startswith("    ") or line.startswith("\t")
        if indented and (in_code or (prev_blank and not in_list)):
            in_code = True
            out.append("")
            continue
        in_code = False
        if line.strip():
            in_list = bool(LIST_ITEM.match(line)) or (in_list and line[0] in " \t")
            prev_blank = False
        else:
            prev_blank = True
        out.append(line)
    return "\n".join(out)


def bare_references(text: str) -> list[str]:
    labels = {m.group(1).lower() for m in DEFINITION.finditer(text)}
    text = DEFINITION.sub(" ", text)
    text = strip_indented_code(FENCED.sub(" ", text))
    for pattern in STRIP:
        text = pattern.sub(" ", text)
    text = re.sub(r"\[([^\]\n]+)\](?:\[([^\]\n]*)\])?", lambda m: " " if (m.group(2) or m.group(1)).lower() in labels else m.group(0), text)
    # One space between words, so "run  #512" reads as "run #512".
    text = re.sub(r"[ \t]+", " ", text)
    found = []
    for m in BARE.finditer(text):
        ref = m.group(0)
        if ref not in found:
            found.append(ref)
    return found


def last_reply(transcript: str) -> str:
    texts: list[str] = []
    with open(transcript, encoding="utf-8") as f:
        for line in f:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict):
                continue
            message = entry.get("message")
            content = message.get("content") if isinstance(message, dict) else None
            blocks = content if isinstance(content, list) else [{"type": "text", "text": content}] if isinstance(content, str) else []
            blocks = [b for b in blocks if isinstance(b, dict)]
            if entry.get("type") == "user":
                # A tool result is part of the assistant's turn; anything else the user sends (text, an image) starts a new one.
                if any(b.get("type") != "tool_result" for b in blocks):
                    texts = []
            elif entry.get("type") == "assistant":
                texts += [b["text"] for b in blocks if b.get("type") == "text" and isinstance(b.get("text"), str)]
    return "\n".join(texts)


def state_dir() -> str:
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "compound-v")


def log_stop(data: dict, refs: list[str], final: str, transcript: bool) -> None:
    """Append this stop to the log. A failure is a warning to the user, never a block."""
    entry = {
        "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "session": data.get("session_id"),
        "cwd": data.get("cwd"),
        "refs": refs,
        "final_refs": bare_references(final),
        "continued": bool(data.get("stop_hook_active")),
        "transcript": transcript,
    }
    try:
        with open(os.path.join(state_dir(), "check-links.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError as e:
        print(json.dumps({"systemMessage": f"check-links: log-only mode could not write its log: {e}"}))


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    if not isinstance(data, dict):
        return
    # Log-only mode can't loop, so it logs a stop another hook continued too.
    log_only = os.path.exists(os.path.join(state_dir(), "check-links.log-only"))
    if data.get("stop_hook_active") and not log_only:
        return
    final = data.get("last_assistant_message")
    final = final if isinstance(final, str) else ""
    turn = ""
    try:
        turn = last_reply(data["transcript_path"])
    except Exception:  # a bad transcript must not stop the final-message check
        pass
    refs = bare_references(turn + "\n" + final)
    if log_only:
        log_stop(data, refs, final, bool(turn.strip()))
        return
    if refs:
        reason = (
            "Your reply names issues or PRs without a link: "
            + ", ".join(refs)
            + ". Rewrite the reply with each one linked to the URL the tracker reports, like [#123](<URL>)."
            + " If a match is not an issue or PR, reword it."
        )
        print(json.dumps({"decision": "block", "reason": reason}))


if __name__ == "__main__":
    if "--test" in sys.argv:
        import tempfile

        # The tests use their own state directory, so a log-only switch on this machine can't change them.
        state = tempfile.TemporaryDirectory()
        os.environ["XDG_STATE_HOME"] = state.name
        failed = [(t, want, got) for t, want in EXAMPLES if (got := bare_references(t)) != want]
        checks = len(EXAMPLES)
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
            f.write("\n".join(json.dumps(e) for e in TRANSCRIPT))
        # The current turn only, without tool results.
        try:
            got = last_reply(f.name)
        finally:
            os.unlink(f.name)
        checks += 1
        if got != "Working on #4.":
            failed.append(("last_reply", "Working on #4.", got))
        # main() checks last_assistant_message even with no transcript.
        import io
        from contextlib import redirect_stdout

        sys.stdin, out = io.StringIO(json.dumps({"last_assistant_message": "Fixed in PR #10."})), io.StringIO()
        with redirect_stdout(out):
            main()
        checks += 1
        if "PR #10" not in out.getvalue():
            failed.append(("main", "a block naming PR #10", out.getvalue()))
        # A stop another hook already continued passes, so blocking can't loop.
        sys.stdin, out = io.StringIO(json.dumps({"last_assistant_message": "Fixed in PR #10.", "stop_hook_active": True})), io.StringIO()
        with redirect_stdout(out):
            main()
        checks += 1
        if out.getvalue():
            failed.append(("main", "no block for a continued stop", out.getvalue()))
        # Odd input fails open; an image-only user turn starts a new reply.
        for odd in ["null", "[]", '{"last_assistant_message": 5}']:
            sys.stdin, out = io.StringIO(odd), io.StringIO()
            with redirect_stdout(out):
                main()
            checks += 1
            if out.getvalue():
                failed.append(("main", f"no block for {odd}", out.getvalue()))
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
            f.write("\n".join(json.dumps(e) for e in [
                {"type": "assistant", "message": {"content": [{"type": "text", "text": "See issue 12."}]}},
                {"type": "user", "message": {"content": [{"type": "image", "source": {}}]}},
                {"message": "oops"},
                {"type": "assistant", "message": {"content": [{"type": "text", "text": "A cat."}]}},
            ]))
        try:
            got = last_reply(f.name)
        finally:
            os.unlink(f.name)
        checks += 1
        if got != "A cat.":
            failed.append(("last_reply after an image", "A cat.", got))
        # Log-only mode: no block and one log line per stop, a continued one too; a log it can't write is a warning.
        os.makedirs(state_dir())
        open(os.path.join(state_dir(), "check-links.log-only"), "w").close()
        log = os.path.join(state_dir(), "check-links.jsonl")
        stop = {"session_id": "s1", "cwd": "/w"}
        stops = [
            ({"last_assistant_message": "Fixed in PR #10."}, ["PR #10"], False),
            ({"last_assistant_message": "All clear."}, [], False),
            ({"last_assistant_message": "See #3.", "stop_hook_active": True}, ["#3"], True),
        ]
        for extra, _, _ in stops:
            sys.stdin, out = io.StringIO(json.dumps({**stop, **extra})), io.StringIO()
            with redirect_stdout(out):
                main()
            checks += 1
            if out.getvalue():
                failed.append(("log-only", "no output", out.getvalue()))
        logged = []
        if os.path.isfile(log):
            with open(log, encoding="utf-8") as f:
                logged = [json.loads(line) for line in f]
        got = [(e["session"], e["cwd"], e["refs"], e["final_refs"], e["continued"], e["transcript"]) for e in logged]
        want = [("s1", "/w", refs, refs, continued, False) for _, refs, continued in stops]
        checks += 1
        if got != want:
            failed.append(("log-only log", want, got))
        if os.path.isfile(log):
            os.remove(log)
        os.mkdir(log)  # unwritable as a file
        sys.stdin, out = io.StringIO(json.dumps({**stop, "last_assistant_message": "Fixed in PR #10."})), io.StringIO()
        with redirect_stdout(out):
            main()
        checks += 1
        try:
            reply = json.loads(out.getvalue() or "{}")
        except ValueError:
            reply = {}
        if "decision" in reply or "could not write" not in reply.get("systemMessage", ""):
            failed.append(("log-only, log unwritable", "a warning and no block", out.getvalue()))
        state.cleanup()
        for t, want, got in failed:
            print(f"FAIL {t!r}: want {want}, got {got}")
        sys.exit(1 if failed else print(f"{checks} checks pass") or 0)
    main()
