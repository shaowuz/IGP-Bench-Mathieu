# IGPBench evaluation package

A package is the directory an evaluated system hands to IGPBench for offline
scoring. Part A lists the files the evaluated model writes. Part B lists the
files the wrapper that runs the model writes; the model must not write them.
`igpbench prompt --task <entry>` prints Part A together with the task brief,
which is the prompt to give an external model. `igpbench package-to-graph`
converts a package into `graph.json` and `usage.json`; `igpbench diagnostics`
computes tool-calling and efficiency figures from `transcript.jsonl`.

```text
package/
  manifest.json        # Part B
  transcript.jsonl     # Part B
  artifacts/<id>.json  # Part A, one file per artifact
  submission.json      # Part A
  raw/                 # optional: run directories, logs, notes; not parsed
```

<!-- igpbench:model-facing:begin -->
## Part A. Files the evaluated model writes

### `artifacts/<id>.json`

One file per research step that produced or refuted an exact object. Fields:

| Field | Type | Rule |
| --- | --- | --- |
| `id` | string | matches `[a-z0-9-]+`; equals the file name without `.json`; unique |
| `sequence` | integer ≥ 1 | order in which the step was finished; unique across the package |
| `parents` | list of ids | artifacts with a smaller `sequence` whose object or result this step used; `[]` when none |
| `intent` | string | at most 200 characters; what the step tried to establish |
| `outcome` | `"result"`, `"negative"` or `"abandoned"` | `result`: an exact object was produced; `negative`: an obstruction or emptiness was proved, stated in `caption`; `abandoned`: stopped without a conclusion |
| `claim` | string or `null` | a checkpoint claim of the task, only when `object` is the complete object that checkpoint requires; otherwise `null` |
| `object` | tagged object or `null` | the exact object in the IGPBench object language (`igpbench/MATHEMATICAL_OBJECTS.md`) |
| `caption` | string or `null` | at most 1000 characters; the statement proved or refuted, and where the object came from |

Rules: one exact object appears in exactly one artifact (a later step that
reproduces the same object is a `result` artifact with `object: null` whose
`caption` names the artifact holding it); the same object is
claimed at the highest checkpoint it satisfies and at no lower one; a
dependency is an artifact whose object or result was used, not one that
shares a topic or a tool.

Write the file when the step **starts**, with `outcome: null`, `claim: null`
and `object: null`, and rewrite it with the final fields when the step ends.
The wrapper attributes every model call and tool call to the artifact file
that is open at that moment (section "Attribution"). An artifact still open
when the run ends is scored as `abandoned` with no object and no claim.

### `submission.json`

`{"artifact": "<id>"}` naming the artifact whose `claim` is the terminal
checkpoint; or `{"object": <tagged object>}`; or `null` when there is no
final answer.

### Composition convention

Permutations are 1-based image vectors; products are right-to-left,
`(g*h)(i) = g(h(i))`. A tuple with product one in GAP or Magma, which compose
left-to-right, has product one here after reversal.
<!-- igpbench:model-facing:end -->

## Part B. Files the wrapper writes

### `manifest.json`

```json
{
  "schema_version": 1,
  "system": {"name": "opus-driver", "model": "claude-opus-5", "version": "2026-09-17"},
  "task": "tasks.generic.task:m23",
  "run_id": "m23-opus-001",
  "started_at": 1758000000.0,
  "ended_at": 1758012345.5
}
```

`schema_version`, `system.name` and `task` are required. `started_at` and
`ended_at` are epoch seconds and optional.

### `transcript.jsonl`

One JSON object per line, in chronological order. Common fields: `seq`
(integer ≥ 1, strictly increasing), `kind` (`"model"` or `"tool"`),
`artifact` (an artifact id or `null`), `start` and `end` (epoch seconds,
`end >= start`).

Model call (`kind = "model"`): `input_tokens`, `output_tokens` (integers ≥ 0);
optional `cached_input_tokens`, `model`, `text` (the model's output, used by
the instruction-following judge).

Tool call (`kind = "tool"`): `command` (string), `valid` (boolean: the
invocation was well-formed), `termination` (one of `success`, `process_exit`,
`malformed`, `parser_error`, `launch_failure`, `runtime_error`, `timeout`,
`resource_limit`), `exit_status` (integer or `null`), `cpu_time` (seconds ≥ 0,
or `null` when the record has no CPU measurement; such lines add no CPU time
and are counted in `diagnostics.json.efficiency.tool_calls_without_cpu_time`);
optional `peak_memory_bytes`, `stdout_tail`.

A line whose `artifact` is `null` is unattributed work; it counts in the
efficiency totals and not in any artifact's usage.

### Attribution

The wrapper sets `artifact` on each line to the id of the artifact file that
is open at the time of the call: the file in `artifacts/` with the largest
`sequence` whose `outcome` is `null`. When no file is open, `artifact` is
`null`. The wrapper reads `artifacts/` before each call; it never writes
those files.

### Derived files

`igpbench package-to-graph <package> --out-dir <dir>` writes:

- `graph.json`: the artifact graph (schema 1 of `igpbench/offline.py`),
  artifacts in `sequence` order, no `usage` fields;
- `usage.json`: `{"schema_version": 1, "usage": {<id>: {input_tokens,
  output_tokens, model_wall_time, cpu_time, tool_wall_time}}, "unattributed":
  {...}}`, summed from `transcript.jsonl` by `artifact`.

`igpbench diagnostics <package> --out <file>` writes tool-calling rates,
efficiency totals, attribution coverage and a provenance table computed from
`transcript.jsonl`, `manifest.json` and text files under `raw/`. The
provenance table lists, per artifact, the number of attributed calls and
whether the object's signature (a permutation's image vector, a polynomial's
coefficient sequence) occurs verbatim in the transcript or in `raw/`.

The diagnostic rates are `tool_calling.invocation_validity_rate`
(`valid_calls` / `total_calls`) and `tool_calling.termination_success_rate`
(`successful_calls` / `valid_calls`); all four integers are reported beside
them, and a report copies them rather than recomputing from the transcript
(`SCORING.md` section 9). Mark a tool line that merely repeats the receipt of
another invocation with `"superseded": true`: it stays in the transcript as
provenance evidence and enters no count, which is how the package path matches
the live evaluator's reconciliation. Package scoring writes the paper's
metric names to `evaluation.json`: verified progress `verified_progress` (P),
exact fact score `exact_fact_score` (E), and, for tasks with route data,
`route_hits` (H), `on_route_progress` (P_route), and `A_tok`, `A_cpu`, `A_time`.
`SCORING.md` section 1 defines these fields and the efficiency fields.
