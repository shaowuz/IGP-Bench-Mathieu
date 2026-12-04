# IGP-Bench · The five Mathieu groups

Can a mathematical research agent recognize when its own computation rules out a route? This release contains the five Mathieu tasks from *Knowing When to Stop*, their exact checkpoint evaluators, and the published results for 90 agent runs. Each task asks for a polynomial over the rationals whose splitting field has the specified Galois group. Agents can earn credit for verifiable intermediate constructions.

[Read the paper](https://www.shaowuzhang.com/files/knowing-when-to-stop.pdf) · [M23 case study](M23_CASE.md) · [Reproduction notes](REPRODUCIBILITY.md)

| Group | Natural degree | Group order | Checkpoints | Agent runs with a verified polynomial |
|---|---:|---:|---:|---:|
| [M11](M11.json) | 11 | 7,920 | 5 | 3 / 18 |
| [M12](M12.json) | 12 | 95,040 | 5 | 5 / 18 |
| [M22](M22.json) | 22 | 443,520 | 5 | 8 / 18 |
| [M23](M23.json) | 23 | 10,200,960 | 7 | 0 / 18 |
| [M24](M24.json) | 24 | 244,823,040 | 5 | 0 / 18 |

## Reproduce the paper's main table

Start with Python 3.11 or later. The table check uses only the standard library.

```sh
git clone https://github.com/shaowuz/IGP-Bench-Mathieu.git
cd IGP-Bench-Mathieu
python3 reproduce.py tables
```

[Per-run scores from Table 14](table14_runs.csv) · [Published means from Table 3](table3_reference.csv)

The script checks that every model–group pair has two rows, reconstructs 99 model-level means, and counts the 16 terminal successes. It excludes undefined observations separately for each metric. The largest difference from Table 3 is 0.05 points because Table 14 prints rounded values. The ten GALOIS reference runs form a separate comparison.

## Verify mathematical work

```sh
# Expand the complete evaluator source and five case directories in a packaged checkout.
test -d tasks || python3 -m zipfile -e mathieu-source.zip .
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python reproduce.py examples
python reproduce.py check M23 examples/M23.json
```

The five example objects come from actual runs. Four contain generating tuples. The M22 example contains a braid orbit whose size the evaluator recomputes as six. Each example carries its original artifact and run identifiers.

The M23 stopping example also has a standalone check. With GAP and its character-table library installed, run `gap -q m23_obstruction.g`. It reports the inversion action that obstructs the route over the rationals. With licensed Magma on your PATH, `python reproduce.py references` recomputes the natural-action group IDs for the ten reference endpoints. The M22 endpoints use the specialization at T = 1 of the family actually returned.

## Evaluate another agent

```sh
python reproduce.py prompt M23 > M23-prompt.md
python reproduce.py score M23 demo-package m23-demo-result
```

The demo replays one archived tuple as a one-artifact package. The expected score is 3/100, with a verified generating tuple and no terminal polynomial. To run a fresh evaluation, give the agent the generated prompt and an empty output directory. Record its artifacts using the specified package format, then run the same scoring command on that directory. Some checkpoints use GAP, SageMath, or Magma. See the reproduction notes for dependencies, access conditions, and the scope of historical replay.

## Citation

Shaowu Zhang, Jan Safrata, Brent Kong, Eric Lu, Sathvik Redrouthu, Caiman Moreno-Earle, and Tony Yue Yu. *Knowing When to Stop: IGP-Bench and the Multi-Agent System GALOIS for the Inverse Galois Problem.* 2026. [Preprint](https://www.shaowuzhang.com/files/knowing-when-to-stop.pdf)
