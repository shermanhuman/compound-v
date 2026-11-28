## Review checks

Checks marked 🔍 call for research into the libraries and outside APIs the diff touches, at the versions the project actually pins (`mix.lock`, `go.mod`, `package.json` and lockfile, Dockerfiles). It isn't optional, and it never comes from memory. When the diff touches none, say so in one line under *Sources*.

**How to research** (this list is also what a plan's *Research* part follows). Take the steps in order and stop when the question is answered; go on to the next when a step isn't available, refuses the call, or doesn't cover the version or the question:
1. For a public library, a docs lookup tool for pinned versions when one is among your tools (an MCP server that resolves a library and returns its docs for a given version). A query names only the library and the concept, never private code, names or task wording.
2. The language's own docs for that version: `go doc` against the module cache, `pkg.go.dev/<module>@<version>`, `hexdocs.pm/<pkg>/<version>`, or the vendor's versioned docs.
3. API reference skills the user's rules install for a service.
4. The web, preferring the vendor's docs to blog posts.

List every source you opened in the report's *Sources* section; a search result you didn't open isn't a source. Without web or docs access, still run each 🔍 check from the code, and add "research not assessed: no web access" to its Coverage row.

---

### 🎯 1. `correctness` — does it do what was asked?

Walk through every step of the plan (in its home, when there is one). Confirm the code delivers each one. Then fill the report's *Goal* table ([SKILL.md](../SKILL.md)) from the restatement's *Done when* and the user stories: walking the steps can't find a goal no step names. A *Done when* item this change is meant to deliver and doesn't is must-fix `spec-drift`. Code that departs from the plan's *Functions and interfaces* or *Diagram* without a plan revision is `spec-drift` too: must-fix when another component or a story relies on the fact that changed, otherwise polish, fixed by revising the plan.
Cross-check accepted scope against deferred ideas; a deferred idea is not a missing requirement unless explicitly included in the task.
Read the repository's own rules (`AGENTS.md`, `CLAUDE.md`, rules folders) — flag any violation. They are non-negotiable.
Verify return values, status codes, and error types match the contracts defined.
Trace every conditional branch. Confirm all expected states are handled, not just the happy path.
Check pre/post conditions: what must be true before calling a function, and what must be true after it returns? Flag any violations.
Flag hardcoded solutions that only work for specific test inputs. The code must solve the general problem.
Where the change merges, deduplicates or shows once something that appeared twice, check the two were the same fact, not just the same text (`merged-facts` in [causes.md](causes.md)).

---

### 🚧 2. `edges` — what breaks at the boundaries? 🔍

**Stack research:** Search for common edge cases and error patterns for the pinned versions.

Test the boundaries: nil, empty, zero, max, negative, off-by-one. If any are unhandled, flag them.
Trace resource lifecycle — files, connections, goroutines must be released on ALL paths, including error paths.
Follow every error. It must be wrapped with context (e.g., `fmt.Errorf %w` in Go, `raise ... from` in Python, `Kernel.reraise` in Elixir), never swallowed or silently ignored.
Check for race conditions. Shared state needs guards: mutexes, channels, or atomics. Maps, slices, and dicts shared across goroutines without synchronization are bugs.
Simulate partial failure: if step 3 of 5 fails, are steps 1-2 cleaned up or left dangling?
Consider external failures: what happens when the API/DB/filesystem is unavailable or slow?
Watch for type coercion traps: charset, timezone (DST, leap years, leap seconds), integer overflow for the language version in use.
Check for retry/recovery: transient failures (network timeouts, 503s) should be retried where appropriate, and every retry must be safe: the operation is idempotent or carries a stable idempotency key, and an ambiguous failure (a timeout after sending) is replayed only when the operation is idempotent (naturally, or under a still-valid idempotency key), otherwise reconciled before acting again. See patterns D3, D5 and D8 in [patterns.md](patterns.md).

---

### 🛡️ 3. `security` — close the doors 🔍

**Stack research:** Search for CVEs, security advisories, and OWASP ASVS misconfigurations for the pinned versions.

Search for hardcoded secrets and credentials. Search logs for leaked tokens or PII. Flag both.
Trace user input from entry to use. Sanitize before queries, commands, file paths, and templates.
Check every entry point for auth/authz — including background jobs, webhooks, and admin routes.
Look for unsafe defaults: permissive CORS, debug mode in prod, open ports, wildcard origins. Tighten them.
Check dependencies against known CVEs. Flag any at vulnerable versions.
Verify cryptographic usage: no weak algorithms, no hardcoded IVs, sufficient key lengths.
Check session management: session IDs regenerated on auth, HttpOnly/Secure cookie flags, session termination on logout/inactivity.
Check IaC files too: Kubernetes manifests, Dockerfiles, Terraform — not just application code.

---

### ⚡ 4. `perf` — don't waste cycles 🔍

**Stack research:** Search for common performance pitfalls for the pinned versions.

Find N+1 queries and unbounded loops over external data. Batch or paginate them.
Look for unnecessary allocations or copies in hot paths. Eliminate them.
Check timeouts on network/DB calls, bounded reads on untrusted input, and pagination on list endpoints. Report missing controls where the operation needs them; a local file read does not require pagination.
Check for blocking operations in async/concurrent contexts. They stall everything.
Flag large payloads loaded fully into memory. Use streaming where the data size is unbounded.
Check database queries for missing indexes. Queries on unindexed columns are silent performance killers.

---

### 🧪 5. `tests` — prove it works

Apply the test-value policy in `compound-v:testing`: assess distinct failures, test layer, fixture size, behavioral assertions and runtime cost. Flag redundant coverage as well as missing coverage; new code does not automatically require a new test.
For claims of existing coverage, inspect the cited file and test: confirm it exists and exercises the claimed behavior or failure. An unsupported claim is a coverage gap.
Run appropriate checks or reuse still-valid results with evidence; follow the repository's requirements for final validation. Do not mistake a fast subset for complete feature coverage.
Check that changed behavior and relevant boundary/error cases have meaningful coverage. Retain populated negative examples when fixtures shrink; a passing assertion on empty data may prove nothing (`vacuous-check` in [causes.md](causes.md)).
A change that touches many places (a migration, rename or swap) is proved by its outcome, the rendered output or the live state, not by tests that ban old spellings one at a time (`many-sites-proof` in [causes.md](causes.md)).
Check error paths explicitly. Happy-path-only tests give false confidence.
Read the test names. Each should describe the scenario: `TestEmptyInputReturnsError`, not `TestProcess`.
Verify test independence: tests must run in any order without shared state. Shared mutable state between tests causes flaky failures.
Flag flaky indicators: tests that depend on timing, network availability, or filesystem state without proper setup/teardown.

---

### 📐 6. `design` — keep it simple and idiomatic 🔍

Give each function and type a single responsibility. If it does two things, split it.
Use names that describe purpose, not implementation: `fetchUser` not `getData`, `hardRulesFile` not `file2`.
Extract constants and config. No magic numbers, no magic strings scattered through the code.
Separate concerns: business logic apart from I/O, transport, and presentation.
Minimize coupling: changing module A shouldn't require touching module B.
Apply the 2-minute rule: can a new team member understand this function in under 2 minutes? If not, simplify.
Match patterns to the latest framework best practices for the pinned versions.

**Idiomatic code** 🔍 — search for "idiomatic [language] [version]":

Use language-native constructs: list comprehensions in Python, channels in Go, pattern matching in Elixir.
Follow the language's style guide: Effective Go, PEP 8, Elixir formatter.
Prefer standard library over reinventing. Use `slices.Contains` in Go 1.21+, not a manual loop.
Match naming conventions: camelCase vs snake_case, exported vs unexported.
Handle errors the language's way: Go returns errors, Elixir uses ok/error tuples, Python raises exceptions.

---

### 🔁 7. `dry` — single point of truth

Find duplicated knowledge: a rule, constant, schema or policy stated in more than one place, so that changing one leaves the other wrong (pattern S1 in [patterns.md](patterns.md); `two-owners` in [causes.md](causes.md)). Our own copy of an outside tool's or API's behaviour (hand-written shell or SQL parsing, an assumed payload shape) is a second owner too: prefer the real tool or parser, or test against it.
Similar-looking lines are not duplication. Below three occurrences of merely similar code, leave it (Rule of Three).

---

### 🪓 8. `yagni` — build it now, not "just in case"

Apply YAGNI: only implement features when you actually need them. Focus on current requirements, not hypothetical future ones.

**Technique:** `rg`/search for actual callers before accepting an abstraction. If nothing calls it, flag it.

Flag abstractions (interfaces, generics, factories) that serve no current caller. Remove or simplify them.
Cut "future-proofing" for unconfirmed requirements. Refactor later when real needs arise.
Replace sophisticated patterns (strategy, visitor, plugin system) with simple functions wherever possible.
Remove config or extension points nobody asked for. Keep the code lean and maintainable.
Don't optimize without evidence. Flag premature optimization that lacks measured bottleneck data.
Use the Rule of Three as a default heuristic for extraction; prefer one source of truth sooner when duplicated policy or invariants would otherwise drift.
Flag deep inheritance hierarchies (3+ levels) — they usually indicate premature abstraction.

---

### 📋 9. `logging` — make it debuggable in production

Use correct log levels: INFO for expected operations, WARN for recoverable issues, ERROR for failures requiring attention.
Exclude sensitive data from logs: secrets, tokens, PII, full request bodies. Search and flag any leaks.
Include sufficient context: request IDs, correlation/trace IDs, relevant parameter values, timestamps. "Error occurred" alone is useless.
Keep structured logging format consistent with project conventions (slog, zerolog, etc.).
Find silent failures: code paths that swallow errors without logging. Ensure failures are observable at an appropriate boundary without logging the same error at every layer.
Consolidate related log entries: prefer canonical/wide events (one structured log per request) over scattered individual log lines.
Watch log volume: excessive logging causes cost and performance issues in production. Flag unnecessary INFO/DEBUG in hot paths.

---

### 📝 10. `docs` — explain the why, not the what

Document public APIs: function signatures, expected inputs, outputs, and error conditions.
Add comments that explain _why_ the approach was chosen. Don't restate what the code does — the code already says that.
Update README/docs when user-facing behavior, CLI flags, or configuration options change.
Document migration steps and deprecation notes when replacing old behavior.
Flag and remove commented-out code. It's not documentation — it's clutter. Use version control.
Flag outdated comments that don't match current code behavior. A wrong comment is worse than no comment.

---

## Light pass (prose-only pull requests)

Run this instead of the ten checks when the review loop picks the light tier, and on the prose files of a full-tier diff. Prose goes wrong by saying something false or by leaving other text saying the old thing, so check against reality, not style.

1. **Every claim is true.** Check each statement against the code, the command-line tool or the version it describes. Run commands where it's cheap, and use `--help` and `--dry-run` where they exist.
2. **Every name exists.** Paths, flags, commands, links, anchors and identifiers resolve.
3. **Nothing else still says the old thing.** Before writing findings, search the whole repository, unconditionally, for statements the change made stale (`git grep` for the old names, commands and phrasing). Report every hit as part of the same finding.
4. **`docs`**, as in check 10.

The coverage table lists these four checks only.

## Instructions pass (agent-instruction files)

Run this instead of the ten code checks on `AGENTS.md`, `CLAUDE.md`, rules folders, skills, subagent definitions, commands and hook text. These files are text, but they change how every session behaves, so they get more scrutiny, not less.

1. **Followable.** Each rule says what to do and when, concretely enough that two sessions would act the same way; the why only where the rule would be misapplied without it. Flag rules that read well but don't decide anything.
2. **Consistent.** Nothing contradicts another instruction file, a skill, a hook or a logged decision. Search them all for the topic, not just the changed file.
3. **Fires where intended.** Triggers, skill descriptions, `paths:` scopes and hook matchers match the situations the rule is for, and nothing broader.
4. **Real.** Commands, flags, paths, file names and versions exist. Run `--help` where it's cheap.
5. **Both hosts.** It works in every host the repository targets, or says where it doesn't (tool names, question tools, hook support, sandboxes).
6. **Said once.** The same rule isn't restated in several places that will drift apart; point to the one home instead.
7. **Brief.** Every word costs context in each session that loads it, always-on text most. Flag restatements, more than one example of the same thing, and hedges. Cut what a skill or a linked file could carry instead.
8. **Current practice.** Fetch today's official guidance for what the diff touches: the host's docs for skills, rules files, hooks, plugins and memory, the model vendor's prompting guide, and the other host's equivalents when the repository targets both. Never answer this check from memory; best practice changes fast. If you can't fetch live pages (no network, cached-only search), say so and mark the check Not assessed with no sources. Otherwise list each source in the report's Sources table. Flag where the change diverges, and where sources disagree, cite both and say what each would mean for the change instead of picking one.
9. **Act it out.** Walk at least three concrete situations through the changed text as an agent would follow it, one of them an awkward input or edge case, and report what the agent does in each. A wrong action in any of them is a finding.
10. **Whose choice.** Every surface, default and name the user will see, and everything they'll be asked, traces to a decision the user logged; wording is left to the reviewers. Report any that doesn't as a question for the user, not as a fix.
11. **Evidence and cost.** For each added or changed rule: its type (guardrail, process or economy), what it prevents or produces, and how it will be measured. Report the always-on characters added or removed, and the total against the host's cap for session-start context.
12. **History.** Where the user's rules name a rough-edge or feedback log, read its entries for the skill or rule: does the change address them, or bring one back?
13. **Across plugins.** Search the other installed plugins, rules files and memories for the same rule. It keeps one home; elsewhere a pointer.
14. **Does what was asked.** Check 1's plan walk, *Goal* table and departure rule, on the instruction text.

The coverage table lists these fourteen, plus the code checks for any code and the light-pass items for any prose in the same diff. Checks 9 and 11 report in Details; check 8 fills the Sources table; check 10 fills Questions for the user.

