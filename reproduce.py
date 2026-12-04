"""Reproduce published Mathieu results and evaluate new mathematical witnesses."""
import argparse
import csv
import itertools
import json
import shutil
import subprocess
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
GROUPS = ("M11", "M12", "M22", "M23", "M24")
TRANSITIVE_ID = {"M11": 6, "M12": 295, "M22": 38, "M23": 5, "M24": 24680}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(name):
    path = ROOT / "data" / name
    if not path.is_file():
        path = ROOT / name
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def task_for(group):
    from tasks.research.task import make_task
    row = next(row for row in read_json(ROOT / "data/tasks.json") if row["group"] == group)
    return make_task(SimpleNamespace(**row, registered=True))


def reproduce_tables():
    rows = read_csv("table14_runs.csv")
    reference = read_csv("table3_reference.csv")
    models = [row["model"] for row in reference]
    cells = [(row["model"], row["group"], row["run"]) for row in rows]
    if len(set(models)) != 9 or Counter(cells) != Counter(itertools.product(models, GROUPS, ("1", "2"))):
        raise ValueError("Expected two runs for each of nine models and five groups")
    worst = Decimal(0)
    for expected in reference:
        subset = [row for row in rows if row["model"] == expected["model"]]
        for key, published in expected.items():
            if key == "model":
                continue
            values = [Decimal(row[key]) for row in subset if row[key] != "N/A"]
            difference = abs(sum(values) / len(values) - Decimal(published))
            if difference > Decimal("0.1"):
                raise ValueError(f"{expected['model']} {key}: disagreement of {difference}")
            worst = max(worst, difference)
        print(f"{expected['model']:18} P = {sum(Decimal(r['progress']) for r in subset) / len(subset):5.1f}")
    passed = Counter(r["group"] for r in rows if Decimal(r["poly_pct"]) == 100)
    counts = [passed[g] for g in GROUPS]
    if counts != [3, 5, 8, 0, 0]:
        raise ValueError(f"Terminal counts disagree: {counts}")
    print(f"90 runs, 99 model means checked. Largest rounding difference = {worst}.")
    print("Terminal successes: " + ", ".join(f"{g} {passed[g]}/18" for g in GROUPS))


def check_witness(group, data):
    if data.get("group", group) != group:
        raise ValueError("Witness belongs to a different group")
    spec = task_for(group).evaluation_spec
    checkpoint = next((c for c in spec.checkpoints if c.claim == data["claim"]), None)
    if checkpoint is None:
        raise ValueError(f"Unknown checkpoint {data['claim']!r} for {group}")
    if checkpoint.format_validator:
        checkpoint.format_validator(data["object"])
    result = checkpoint.verifier(data["object"])
    print(json.dumps(dict(group=group, claim=checkpoint.claim, status=result.status.value,
                          details=result.details, message=result.message), ensure_ascii=False))
    return result.status.value == "verified"


def reference_check(groups, proof):
    magma = shutil.which("magma")
    if not magma:
        raise ValueError("Install a licensed Magma executable on PATH for reference checks")
    for group in groups:
        n = int(group[1:])
        entries = read_json(ROOT / "reference" / f"{group}.json")
        if group == "M22":
            terms = read_json(ROOT / "reference/M22_family.json")["terms_coefficient_T_exponent_V_exponent"]
            at_one = [sum(c for c, i, j in terms if j == k) for k in range(n + 1)]
            if any(e["coefficients"] != at_one for e in entries):
                raise ValueError("M22 specialization at T=1 differs from the family")
        for e in entries:
            coeff = e["coefficients"]
            if len(coeff) != n + 1 or not all(type(v) is int for v in coeff):
                raise ValueError("Invalid coefficient vector")
            proof_line = "assert GaloisProof(f, D);" if proof else ""
            script = f"""
P<x> := PolynomialRing(Integers());
f := PrimitivePart(P!{coeff});
assert Degree(f) eq {n} and IsIrreducible(ChangeRing(f, Rationals()));
G, _, D := GaloisGroup(f);
H := TransitiveGroup({n}, {TRANSITIVE_ID[group]});
assert Order(G) eq Order(H);
id := TransitiveGroupIdentification(G);
assert id eq TransitiveGroupIdentification(H);
{proof_line}
printf "MATHIEU_PASS %oT%o\\n", Degree(f), id;
quit;
"""
            proc = subprocess.run([magma, "-b"], input=script, text=True, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT)
            verdicts = [s for s in proc.stdout.splitlines() if s.startswith("MATHIEU_PASS ")]
            if proc.returncode or len(verdicts) != 1 or "error" in proc.stdout.lower() or "failed" in proc.stdout.lower():
                raise ValueError(e["run"] + " failed:\n" + proc.stdout)
            print(f"{e['run']}  {verdicts[0].split()[1]}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="command", required=True)
    cmds.add_parser("tables", help="reconstruct Table 3 from Table 14 (standard library)")
    cmds.add_parser("examples", help="independently verify five archived witnesses")
    prompt = cmds.add_parser("prompt", help="emit the self-contained prompt for an external agent")
    prompt.add_argument("group", choices=GROUPS)
    check = cmds.add_parser("check", help="evaluate a single checkpoint witness JSON")
    check.add_argument("group", choices=GROUPS)
    check.add_argument("file", type=Path)
    ref = cmds.add_parser("references", help="recompute GALOIS reference identifications with Magma")
    ref.add_argument("--group", choices=GROUPS)
    ref.add_argument("--proof", action="store_true", help="add Magma's slower GaloisProof verification")
    score = cmds.add_parser("score", help="score a newly recorded external evaluation package")
    score.add_argument("group", choices=GROUPS)
    score.add_argument("package", type=Path)
    score.add_argument("output", type=Path, help="new output directory")
    args = parser.parse_args()
    if args.command == "tables":
        reproduce_tables()
    elif args.command == "prompt":
        from igpbench.package import external_prompt
        print(external_prompt(task_for(args.group)))
        print(f"\nUse {args.group} as the task field in manifest.json.")
    elif args.command == "examples":
        outcomes = [check_witness(g, read_json(ROOT / "examples" / f"{g}.json")) for g in GROUPS]
        return int(not all(outcomes))
    elif args.command == "check":
        return int(not check_witness(args.group, read_json(args.file)))
    elif args.command == "references":
        reference_check([args.group] if args.group else GROUPS, args.proof)
    elif args.command == "score":
        from igpbench.package import load_package, package_to_graph, package_usage
        from igpbench.offline import score_graph
        package = load_package(args.package)
        task = task_for(args.group)
        if package.task_entry not in {args.group, task.task_id}:
            raise ValueError(f"Set manifest.task to {args.group!r} or {task.task_id!r}")
        graph = package_to_graph(package)
        args.output.mkdir(parents=True, exist_ok=False)
        _, result = score_graph(graph, task, args.output, run_id=package.manifest.get("run_id", "public-replay"),
                                usage=package_usage(package) if package.transcript is not None else None)
        print(f"Saved {args.output / 'evaluation.json'}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ImportError, OSError, ValueError, KeyError) as exc:
        sys.exit(str(exc))
