# What can be reproduced

| Material | Source | How to check it |
|---|---|---|
| 90 agent runs, nine systems, five groups, two repetitions | Published Table 14 | `python3 reproduce.py tables` reconstructs the 11 means per system in Table 3 |
| Five task briefs and 27 checkpoints | Frozen research evaluator, revision `99c1025` | `python reproduce.py prompt GROUP` and `python reproduce.py check GROUP FILE` |
| One exact checkpoint witness per group | GPT-5.6 Sol, second campaign, revision `9513d44` | `python reproduce.py examples` recomputes all five verdicts |
| Five artifact graphs with 146 records | Same five archived runs | Inspect the parent identifiers, claims, historical verification statuses and output-token charges in `records/` |
| Ten GALOIS reference results | Paper's separate reference experiment and archived polynomial/family coefficients | `python reproduce.py references` checks degree, irreducibility, group order and natural-action group ID |
| M23 route obstruction | Figure 2 and Appendix G | `gap -q m23_obstruction.g` recomputes the action on the inertia classes |
| A new external agent package | Public package schema and frozen mathematical scorer | `python reproduce.py score GROUP PACKAGE NEW_OUTPUT` |

## Data and versions

The data tables refer to the 90-run public preprint. The SHA-256 of that PDF is `5cb4b156529fae2cf81ff5762eb1b24dd42d0708a4249a68bc10cd9cc8026ab1`. The 90 rows are published measurements at the paper's printed precision. Raw provider transcripts for all 90 runs are unavailable in this release. Aggregating the rows reproduces Table 3. It does not independently regrade 90 historical runs.

The public source tree contains `data/`, `examples/`, `records/`, `reference/`, `igpbench/`, `tasks/`, and a runnable `demo-package/`. The task registry and route ledger are restricted to the five published targets. The mathematical checkpoint code comes from the archived evaluator. The command-line wrapper, release examples, and table cross-check were added for this edition. The paper's retrospective route annotations and stopping metrics remain available in the result tables. A new package scores its recorded artifacts with the released evaluator and available route evidence.

The reference JSON files store integer coefficients in ascending order. The two runs for each group have the same endpoint coefficients. M22 runs recorded a bivariate family; its terms are triples of coefficient, T exponent and V exponent. The verifier specializes at T = 1 and removes scalar content. Repeated endpoints retain their original run identifiers. Magma's group-ID check identifies the computed Galois group. Add `--proof` to request the separate, potentially costly `GaloisProof` step, or `--group M11` to select one group.

## Runtime

Python 3.11+ and SymPy 1.14.0 run the prompts and the five archived witness checks. The standalone obstruction example uses GAP with the character-table library. Further mathematical checkpoints may call GAP, SageMath, or a separately licensed Magma installation. A checker can return `unsupported` when a required computation is unavailable or outside its bounds. The quick reference identification was tested with Magma V2.26-4.

## Fresh evaluations and answer exposure

Give an external agent only its generated prompt, allowed mathematical tools, the permitted literature corpus, and a fresh working directory. The package schema in `PACKAGE.md` distinguishes files written by the agent from usage information supplied by the wrapper. Set the manifest's task field to the group name. Include measured usage for resource-allocation metrics. Without a transcript, token and timing comparisons have no empirical basis.

These five tasks, their witnesses, route annotations and reference answers are public. An internet-enabled agent may retrieve them. Record whether the agent could browse, whether it saw reference files, its model version, tools, corpus and budget. Reuse the cases to test verification or compare research behavior under documented conditions. The paper gave each run up to ten hours and 500,000 output tokens and excluded the recent M23 realization from the agents' corpus. Recreating each historical provider environment and private literature corpus is outside this distribution.

[Paper and experimental protocol](https://www.shaowuzhang.com/files/knowing-when-to-stop.pdf)
