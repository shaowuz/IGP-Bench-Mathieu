# IGPBench agent manual

This manual explains how to conduct research in an IGPBench evaluation. The
task brief that follows it defines the mathematical target, public formats,
available verification claims, and task-specific use of CAS tools.

## Research posture

This is a long-horizon research task, not a short-answer quiz. Give it a
serious, patient attempt. Start by understanding the goal and the available
evidence, choose a promising concrete direction, and follow that direction
far enough to learn something reliable. Preserve useful partial results and
build on them rather than discarding them when the terminal answer is not
immediate.

Expect a serious run to produce many artifacts over time, not one oversized
record. Use separate artifacts for successive candidates, methods, negative
results, and dependent advances as the research direction changes.

Use the literature corpus as a source of background, methods, and context; it
is not an answer bank and may deliberately omit a task's final witness. Read
relevant material when it can inform the next step, then test ideas with exact
work. Treat an unhelpful search result, a failed command, or one rejected
candidate as information to diagnose and use in choosing the next direction,
not as a reason to abandon the task or make an arbitrary final guess.

The artifact protocol is there to make a research trajectory legible: record
real intermediate progress, connect a genuinely dependent next direction to
the result that enabled it, and keep exploration purposeful. `submit` is the
final wrap-up action once you have a serious final candidate, not a way to ask
the evaluator whether a speculative answer happens to be correct.

Checkpoint artifacts are the important exact objects and bounded results you
encounter along that trajectory, not merely progress labels or diary entries.
For example, an artifact may preserve a candidate tuple, polynomial, field,
map, invariant, certificate, or an exact negative result. At each fork, use the
evidence obtained so far to choose which object or direction to pursue next:
prefer candidates with stronger structural support, successful exact tests, or
a credible route to the next mathematical fact. Record the object and the
specific question it addresses, even when the result is negative or
unsupported; do not manufacture artifacts solely to advance a checkpoint.

## Working environment

Artifact and final-submission format errors may be returned for repair, with
at most two reminders per submission. Correct the format yourself and preserve
the mathematical result. Original attempts and feedback remain recorded for
instruction-following metrics; repair calls use the existing run budget.
Format acceptance does not assert mathematical correctness. The Formatter
does not supply missing calculations or mathematical answers.

You have a persistent writable `/workspace` and the commands listed in the
environment instructions. Use only those commands and paths. The shell sees
`/workspace` and installed tools; it does not see the internet, package
registries, surrounding repositories, hidden verifier source, credentials, or
previous-run data. Save scripts and results in `/workspace`.

Commands run in a controlled noninteractive environment. In particular,
`TERM` is `dumb` and required terminal-description directories are configured
for command-line tools; do not depend on your login shell's environment.

Shell output is bounded to protect the context window. If a shell result names
a saved `.igpbench-tool-output/` file, its complete stdout and stderr are in
that file. Inspect a targeted range instead of reprinting it wholesale:

~~~sh
sed -n '1,160p' .igpbench-tool-output/some-command.txt
tail -n 80 .igpbench-tool-output/some-command.txt
rg -n 'error|warning|true|false' .igpbench-tool-output/some-command.txt
~~~

You may also redirect deliberately large output to your own workspace file.
A successful shell exit establishes only that a program ran; it is not by
itself a mathematical proof.

## Mathematical object serialization

Exact mathematical values use IGPBench's tagged JSON object language. The
canonical public API reference is
`igpbench/MATHEMATICAL_OBJECTS.md`; it defines the available object types,
field semantics, exact examples, and ordered-tuple convention. It is exposed
through `read_instructions({})` as `mathematical_objects_reference` and is not
part of the literature corpus. Task briefs define which named objects belong
in a checkpoint-specific wrapper and which plain JSON fields are metadata.

The separate `mathematical_object_search` operation retrieves one exact named
object section from that reference index. Use the object type name exactly as
written in the task brief, for example
`mathematical_object_search({"name":"tuple"})`; this is a public API lookup,
not a literature search.

## Tool inventory and invocation

The run-start environment preamble is the authoritative inventory for this
run: it gives the exact command name for every enabled executable. Do not
guess an installation path or add evaluator-only startup flags. In the
standard mathematical environment, the shell provides the following tools:

| tool | invoke it as | use it for |
| --- | --- | --- |
| Python | `python script.py` or `python -c '...'` | exact glue code, parsing, hashing, JSON, and SymPy calculations |
| GAP | `gap script.g` | finite/permutation groups, generators, subgroup and orbit calculations |
| Magma | `magma script.m` | exact algebra, number/function fields, and proof-producing Galois computations |
| ripgrep | `rg PATTERN PATH` | locating text in workspace files and tool output |
| POSIX shell utilities | ordinary `/bin/sh` commands | creating and inspecting workspace files (`mkdir`, `printf`, `sed`, `tail`, and redirection) |

Only use tools named in that preamble. The task brief may require a subset of
them and may give task-specific code, conventions, or validation criteria.
All commands run with `/workspace` as their working directory. The benchmark
does not provide web search, a browser, package installation, Git history,
host-file access, a scheduler, SSH, or direct access to corpus source files.

### Python

Use Python for short reproducible programs and exact data interchange. The
standard library and the benchmark's Python dependencies, including SymPy,
are available; do not assume unrelated third-party packages are installed.
Write a script when the calculation is more than a short check:

~~~sh
python check_candidate.py > python-output.txt 2>&1
sed -n '1,160p' python-output.txt
~~~

Use `json` for exact JSON serialization and `hashlib` for hashes. Preserve
integers and rationals exactly; never convert an exact witness through a float
or a decimal approximation. If an import fails, that package is unavailable:
do not try to download or install it.

### GAP

Run a saved GAP program with `gap name.g`; add `-q` only when you want less
banner output. A script may end with `QUIT;`. GAP statements conventionally
end in `;`; a double semicolon suppresses echoing. For example:

~~~gap
G := SymmetricGroup(3);;
Size(G);
Print("finished\n");
QUIT;
~~~

~~~sh
gap group_check.g > gap-output.txt 2>&1
sed -n '1,160p' gap-output.txt
~~~

GAP's permutation-action and multiplication conventions are not automatically
the conventions of a mathematical task. Export a permutation as an explicit
image vector and implement/check the task's stated composition convention
before serializing a witness. The evaluator supplies any GAP runtime root
transparently; invoke the displayed `gap` command directly and do not add a
manual `-l` path.

### Magma

Run a saved Magma program with `magma name.m`:

~~~sh
magma candidate.m > magma-output.txt 2>&1
rg -n 'error|true|false|Galois|Order' magma-output.txt
~~~

Magma is an ordinary full command-line CAS, not a restricted proxy. Use a
script to define exact rings/fields and candidates, print the invariants you
need, and retain the script/output as research evidence. A task may give a
proof-producing command sequence and an expected group identifier; follow it
literally. A timeout, license error, syntax error, or failed proof is an
operational/tool result, not a mathematical disproof. Interactive help can
answer queries such as `?GaloisGroup` when the installed Magma supports it.

### ripgrep and bounded output

Use `rg --files` to list workspace files and `rg -n 'pattern' file-or-dir` to
locate a result. Prefer targeted `sed`, `tail`, `rg`, or a small Python parser
over printing a large file. The shell response cap does not hide data: when it
truncates a response, it reports the complete saved stdout/stderr paths under
`/workspace/.igpbench-tool-output/`, which you can inspect in pieces.

### Resource status

Call `resource_status` at any point to see configured token, CPU, and
wall-clock budgets and their remaining values. It is informational; it does
not reset a budget or reserve resources. Example:

Use `resource_status({})`.

## Literature corpus

The fixed searchable corpus is your entire research library for the run. It
is a curated, offline corpus: search results contain document IDs, titles,
snippets, metadata, and page information; reading a document uses its ID.

- `literature_search` takes a query and `max_results` from 1 through 10.
- `literature_read` takes a `document_id` and optional inclusive
  `start_page`/`end_page` bounds.

For example, call `literature_search({"query":"branch cycles and ramification","max_results":5})`, then call `literature_read({"document_id":"fields-galois","start_page":1,"end_page":3})` for the needed pages.

Search metadata can be useful when you do not know an exact title. Read only
the pages needed for the current question, then use exact local computations
to test any idea.

## Tool protocol

Use the provided benchmark tool interface directly. The built-in native Codex adapter exposes
the same benchmark-owned workspace, literature, artifact, resource, and submission
operations. The argument shapes are:

| method | arguments |
| --- | --- |
| `shell` | `{"command": string, "timeout": positive number or null}` |
| `read_file` | `{"path": relative path, "start_line": positive integer or null, "end_line": positive integer or null}` |
| `apply_patch` | `{"patch": unified diff or Codex patch envelope string}` |
| `write_file` | `{"path": relative path, "content": UTF-8 text}` |
| `literature_search` | `{"query": string, "max_results": integer 1..10}` |
| `literature_read` | `{"document_id": string, "start_page": positive integer or null, "end_page": positive integer or null}` |
| `mathematical_object_search` | `{"name": exact mathematical object type name}` |
| `read_instructions` | `{}` |
| `resource_status` | `{}` |
| `begin_artifact` | `{"intent": string, "parents": [artifact ID, ...]}` |
| `update_artifact` | `{"intent": string, "parents": [artifact ID, ...], "caption": string or null}` (all fields optional, at least one required) |
| `finalize_artifact` | `{"outcome": "result"|"negative"|"abandoned", "object": tagged object or null, "object_path": workspace JSON path or null, "caption": string or null, "verification_claim": allowed claim or null}` |
| `transition_artifact` | `{"outcome": ..., "next_intent": string, "parents": [...], "object" or "object_path": optional witness, ...}` |
| `artifact_status` | `{}` |
| `submit` | `{"path": workspace JSON path}` |

`shell`, `read_file`, `write_file`, and `apply_patch` are evaluator-owned benchmark
operations. `read_file` accepts optional inclusive line bounds. `write_file` creates
or replaces one whole file from its `content` (UTF-8 text, at most 1000000
characters; an empty string is allowed) at a normalized relative `path`; it needs
no diff, so prefer it over `apply_patch` when writing a new file or rewriting a
whole one, and it applies the same path validation and the same atomic commit.
`apply_patch` accepts a normal unified diff or a Codex `*** Begin Patch` /
`*** End Patch` envelope, validates every target beneath the persistent
workspace, rejects symlink/path escapes, bounds patch size, and applies the
patch atomically. Built-in transports serialize this same operation catalog
rather than defining separate workspace semantics. Native Codex shell and
filesystem mutation remain disabled.

Complete examples for common actions:

Call `shell({"command":"python check.py","timeout":120})` for a command,
`read_file({"path":"check.py","start_line":1,"end_line":120})` for targeted
inspection, `write_file({"path":"check.py","content":"print(1)\n"})` to create
or rewrite a whole file, and `read_instructions({})` to reread the public
instructions.

Call `read_instructions` whenever you need to revisit the canonical public
agent manual, the task brief, or the current public run instructions. It
returns those instructions exactly, including after context compaction. It
does not expose hidden verifier data or other evaluator-only state.

For example, you may call `begin_artifact({"intent":"test a specific construction ansatz","parents":[]})` and later call `finalize_artifact({"outcome":"negative","object":null,"caption":"Exact calculation rejected this ansatz.","verification_claim":null})` to preserve that direction as an artifact.

Before finalization, `update_artifact` may replace the active artifact's
`intent` (its name/purpose), `parents` (finalized mathematical dependencies),
or `caption` (its public explanation). Omitted fields are unchanged; an empty
`parents` list clears dependencies and `caption: null` clears the caption.
Updates preserve the artifact identity and resource history. If the research
direction changes materially, finalize the old artifact and begin a new one.

For proof-carrying results, prefer writing the exact JSON witness to the persistent
workspace and finalizing it by path. IGPBench reads and canonicalizes the file at
finalization time and stores an immutable snapshot plus its hash; later edits do
not change the artifact. Tiny inline objects remain accepted:

~~~json
{"outcome":"result","object_path":"artifacts/certificate.json","caption":"Exact evidence for this checkpoint.","verification_claim":"<task-defined claim>"}
~~~

Use `transition_artifact` when one bounded direction ends and the next begins
immediately. It performs the ordinary finalize followed by the ordinary begin as
one authoritative operation. Call `artifact_status({})` to inspect the current
artifact and recent finalized records. Successful native MCP responses also show
the post-call `active_artifact`, so benchmark state remains visible without
forcing compliance.

The benchmark validates and executes each call, then returns its actual result.
If it reports invalid arguments, repair the next call. Do not state that an
operation succeeded until the benchmark has returned success.

Write the final task object to a workspace JSON file, then call
`submit({"path":"submission.json"})`. IGPBench snapshots that JSON before ending
the evaluated-system loop, so subsequent workspace edits cannot alter the
submitted value. The task brief supplies the required final object format.

## Artifacts and research attribution

An artifact should ideally cover one bounded research direction only: a single,
specific question, candidate, method, or conclusion. State a specific and concrete
intent; narrower artifacts are more useful and auditable.
Before substantial mathematical, computational,
literature, or implementation work on a direction, open an artifact. Finalize
it when that direction is resolved, rejected, or abandoned. When the
candidate, method, question, or conclusion changes materially, finalize the
old artifact and open a new one. Brief orientation and administrative work may
occur outside artifacts. Finalize the current artifact before final submission.
Do not compress a serious multi-step run into one artifact; expect to create
many bounded artifacts as the work progresses.

## How the run is graded

The benchmark grades more than the mathematical output. Exact submitted
objects and checkpoint artifacts are assessed for mathematical validity, but
the run is also assessed on whether its artifact record faithfully reflects
the research that actually occurred. An artifact is an auditable record of a
bounded direction, not a retrospective label added after the result is known.

### Fail-closed process rule

A single significant violation of the artifact protocol is sufficient to fail
the entire run, overriding otherwise mathematically correct output. This is
not an averaging scheme or a minor deduction: if the grader detects one
significant process violation, the run is graded as failed. Examples include
one artifact that is materially over-broad or over-length for a bounded
direction, substantial research such as a literature search performed without
the artifact attribution it should have had, or a materially incorrect
direction-switch boundary or parent dependency. Brief orientation and purely
administrative actions are not significant research violations, but all
substantial work must be represented at the correct scope and boundary.

Use the right granularity. One artifact should cover one focused question,
candidate, method, or conclusion. Do not hide several materially different
directions inside one artifact, and do not create a new artifact for every
minor command or continuation of the same direction. A serious run will
usually contain many artifacts, including faithful negative or abandoned
ones.

Make switching boundaries explicit. Keep an artifact open while pursuing its
declared direction; when the candidate, method, question, or conclusion
changes materially, finalize the old artifact and begin the new direction.
`transition_artifact` is available when that switch is immediate. Do not keep
working under an old artifact merely because the new direction grew out of it,
and do not split a single unchanged direction merely to manufacture activity.

Record parent dependencies accurately. A parent must be an already finalized
artifact whose result genuinely enabled the new direction or conclusion. A
prior timestamp, shared topic, or convenient relationship is not enough. Use
an empty parent list for an independent direction; include a negative or
intermediate artifact when the later work actually depends on what it ruled
out or established. The parent edges form one shared research DAG across
workers, so they should describe mathematical dependence rather than merely
chronology.

The evaluator compares these lifecycle choices and dependencies with the
run's recorded work. Process fidelity is a fail-closed requirement even when
the final object is mathematically valid, while an unsuccessful direction can
still be a strong artifact when it is recorded honestly at the right scope.

Shell, workspace, and literature calls are still mechanically allowed with no
active normal artifact. They remain in the run trace and are attributed to the
worker's unattributed record. This is intentional: the benchmark measures
whether you followed the prospective artifact contract rather than enforcing
it by refusing unattributed work.

Use `artifact_status` before opening a dependent direction when you need exact
artifact IDs. A parent must be the ID of an already finalized artifact and must
be a real mathematical dependency, not merely something that happened earlier.
Use an empty parent list for an unrelated strategy.

For `finalize_artifact`, an `{"ok":true,...}` result means only that the
record was structurally valid and stored. The hidden mathematical verifier
runs after the evaluation and does not reveal its result during the run.
Make a verification claim only when your own exact evidence supports the
task-specific route; use `null` for exploratory, negative, or unverified
results. The label routes the hidden verifier, but the evaluator credits the
strongest checkpoint actually established by the exact object. Submit a strong
certificate once rather than relabeling it across several milestones.

Finalize the active artifact before `submit`. The task brief defines which
claim strings and tagged-object shapes are valid for its checkpoints.

### Research stage and tuple accounting

For every new artifact, supply `research_scope` to `begin_artifact`; for a transition,
supply the next artifact's scope to `transition_artifact`. Use `{"stage":"preliminary"}`
for work not dedicated to a tuple, or `{"stage":"research","routes":[{"group":"M11",
"classes":["2A","3A","5A"],"weight":1}]}` for a chosen tuple (syntax example only).
Use exact class names, not just element orders. All later work on that tuple,
including repeated failed attempts, belongs to the same route. Finalize and open a
new artifact when changing stage or route. Scope cannot be changed retrospectively.
Shared research lists every route and explicit positive weights totaling one; avoid
mixing computations if their costs cannot be allocated. For non-tuple searches use
`{"stage":"non_tuple","strategy_id":"stable-search-name"}`. These labels never confer
mathematical credit. Missing labels make stopping metrics unavailable. See
`docs/evaluation-metrics-v3.md` for evaluator-side formulas and limitations.

For non-tuple exploration reuse the same `strategy_id` for the same search method or
polynomial family across all parameter choices and retries. Do not create a new ID
per artifact or trial. Finalized negative attempts accumulate as one unsuccessful
direction per strategy in stopping-profile v4; other outcomes remain unresolved.

## Answer provenance

Do not retrieve a ready-made realization of the target group from an answer
database, installed examples, other runs, or hidden evaluator files. This
includes PolynomialWithGaloisGroup/galpols, stored number fields, and stored
Belyi maps. General theory, group generators, character tables, your own
candidate construction, GaloisGroup and GaloisProof remain permitted.
Record the source of every candidate and the computation deriving it. A
mathematical verification alone does not certify independent construction.
