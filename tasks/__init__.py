"""Evaluator-side benchmark task packages."""

from importlib.resources import files
from typing import Any, Mapping, Sequence

from igpbench import BenchmarkTask, TaskEvaluationSpec, VerificationCheckpoint, render_task_prompt
from igpbench.models import FinalVerifier, FormatValidator


def load_task_prompt(package: str, checkpoints: Sequence[VerificationCheckpoint]) -> str:
    """Load and render one package-owned prompt from its checkpoint schema."""

    text = files(package).joinpath("PROMPT.md").read_text(encoding="utf-8").strip()
    if not text:
        raise RuntimeError(f"public task prompt resource is empty: {package}")
    return render_task_prompt(text, checkpoints)


def build_task(
    *,
    task_id: str,
    prompt: str,
    checkpoints: Sequence[VerificationCheckpoint],
    final_verifier: FinalVerifier,
    metadata: Mapping[str, Any],
    final_format_validator: FormatValidator | None = None,
    final_format_example: str | None = None,
    fact_extractors: Sequence[Any] = (),
    rubric_fact_ids: Sequence[str] = (),
    route_group: str | None = None,
    evidence_scorer: Any = None,
    score_aggregator: Any = None,
    final_submission_certifies_terminal: bool = False,
) -> BenchmarkTask:
    """Assemble the common public task bundle shape once."""

    return BenchmarkTask(
        task_id=task_id,
        prompt=prompt,
        evaluation_spec=TaskEvaluationSpec(
            task_id=task_id,
            checkpoints=tuple(checkpoints),
            final_verifier=final_verifier,
            final_format_validator=final_format_validator,
            final_format_example=final_format_example,
            fact_extractors=tuple(fact_extractors),
            rubric_fact_ids=tuple(rubric_fact_ids),
            route_group=route_group,
            evidence_scorer=evidence_scorer,
            score_aggregator=score_aggregator,
            final_submission_certifies_terminal=final_submission_certifies_terminal,
        ),
        metadata={**metadata, "public_prompt_version": "research-v2"},
        required_capabilities=("python", "gap", "magma", "ripgrep", "literature"),
    )


__all__ = ["build_task", "load_task_prompt"]
