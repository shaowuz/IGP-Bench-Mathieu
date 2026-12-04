"""Shared exact helpers for IGPBench verifier tasks.

The public object language lives in :mod:`igpbench.objects`.  This module only
turns canonical exact objects into proof-producing SymPy/Magma computations;
it never interprets free-form prose supplied by an evaluated system.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

from sympy import Poly, Rational as SymRational, factor_list, isprime, oo, symbols

from igpbench import VerificationResult, VerificationStatus
from igpbench.objects import canonicalize_object

RESULT_PREFIX = "IGPBENCH_RESULT:"
STAGE_PREFIX = "IGPBENCH_STAGE:"
REASON_PREFIX = "IGPBENCH_REASON:"
ERROR_PREFIX = "IGPBENCH_ERROR:"
DEFAULT_MAGMA_MAX_DEGREE = 120
MAGMA_TAIL_LINES = 12
MAGMA_TAIL_CHARS = 200
_MAGMA_CACHE: dict[str, VerificationResult] = {}
_MONODROMY_CACHE: dict[str, VerificationResult] = {}
MAX_TERMS = 500
MAX_COEFFICIENT_BITS = 1_000_000


class WitnessError(ValueError):
    pass


def verified(*, band: int | None = None, message: str | None = None, **details: Any) -> VerificationResult:
    return VerificationResult(VerificationStatus.VERIFIED, message=message, details=details, certified_band=band)


def not_verified(message: str, **details: Any) -> VerificationResult:
    return VerificationResult(VerificationStatus.NOT_VERIFIED, message=message, details=details)


def unsupported(message: str, **details: Any) -> VerificationResult:
    return VerificationResult(VerificationStatus.UNSUPPORTED, message=message, details=details)


def fraction(
    obj: Mapping[str, Any], *, max_coefficient_bits: int = MAX_COEFFICIENT_BITS
) -> Fraction:
    canon = canonicalize_object(obj)
    if canon["type"] == "integer":
        value = Fraction(canon["value"], 1)
    elif canon["type"] == "rational":
        value = Fraction(canon["value"]["numerator"], canon["value"]["denominator"])
    else:
        raise WitnessError("coefficient must be an exact integer or rational")
    if (
        value.numerator.bit_length() > max_coefficient_bits
        or value.denominator.bit_length() > max_coefficient_bits
    ):
        raise WitnessError("coefficient exceeds verifier size bound")
    return value


def q_polynomial(
    obj: Mapping[str, Any],
    *,
    variable: str = "X",
    max_terms: int = MAX_TERMS,
    max_coefficient_bits: int = MAX_COEFFICIENT_BITS,
) -> tuple[dict[str, Any], Poly]:
    canon = canonicalize_object(obj)
    if canon["type"] != "polynomial":
        raise WitnessError("expected a tagged polynomial")
    value = canon["value"]
    if value["coefficient_ring"] != "Q" or value["variable"] != variable:
        raise WitnessError(f"expected a polynomial over Q in variable {variable}")
    if len(value["terms"]) > max_terms:
        raise WitnessError("too many polynomial terms")
    x = symbols(variable)
    expr = 0
    for term in value["terms"]:
        c = fraction(term["coefficient"], max_coefficient_bits=max_coefficient_bits)
        expr += SymRational(c.numerator, c.denominator) * x ** term["exponent"]
    return canon, Poly(expr, x, domain="QQ")


def qt_polynomial(
    obj: Mapping[str, Any],
    *,
    max_terms: int = MAX_TERMS,
    max_t_degree: int | None = None,
    max_coefficient_bits: int = MAX_COEFFICIENT_BITS,
) -> tuple[dict[str, Any], Poly]:
    canon = canonicalize_object(obj)
    if canon["type"] != "multivariate_polynomial":
        raise WitnessError('expected a tagged multivariate_polynomial F(T,X)')
    value = canon["value"]
    if value["coefficient_ring"] != "Q" or value["variables"] != ["T", "X"]:
        raise WitnessError('F must be over Q with variables exactly ["T","X"]')
    if len(value["terms"]) > max_terms:
        raise WitnessError("too many F(T,X) terms")
    T, X = symbols("T X")
    expr = 0
    for term in value["terms"]:
        tdeg, xdeg = term["exponents"]
        if max_t_degree is not None and tdeg > max_t_degree:
            raise WitnessError("T-degree exceeds the verifier size bound")
        c = fraction(term["coefficient"], max_coefficient_bits=max_coefficient_bits)
        expr += SymRational(c.numerator, c.denominator) * T**tdeg * X**xdeg
    return canon, Poly(expr, X, domain="QQ(T)")


def integer(obj: Mapping[str, Any]) -> int:
    """Decode a tagged exact integer used as a discrete certificate datum."""

    canon = canonicalize_object(obj)
    if canon["type"] != "integer":
        raise WitnessError("expected an exact integer")
    return canon["value"]


def specialize_qt_polynomial(
    obj: Mapping[str, Any], parameter: Mapping[str, Any]
) -> tuple[dict[str, Any], Poly]:
    """Specialize an exact ``F(T, X)`` at a tagged rational value of ``T``.

    This deliberately returns a SymPy polynomial rather than a serialized
    object: callers normally compare it with another submitted exact
    polynomial up to a nonzero rational scalar.  The comparison is made from
    coefficients, never from a published coefficient list or an artifact hash.
    """

    canon, poly = qt_polynomial(obj)
    value = fraction(parameter)
    T, X = symbols("T X")
    specialized = Poly(
        poly.as_expr().subs(T, SymRational(value.numerator, value.denominator)),
        X,
        domain="QQ",
    )
    if specialized.is_zero:
        raise WitnessError("specialization is the zero polynomial")
    return canon, specialized


def same_q_polynomial_up_to_scalar(left: Poly, right: Poly) -> bool:
    """Test equality in ``Q[X]`` modulo a nonzero rational scalar."""

    if left.is_zero or right.is_zero or left.degree() != right.degree():
        return False
    return left.monic() == right.monic()


def unramified_frobenius_data(poly: Poly, prime: int) -> dict[str, Any]:
    """Compute exact Frobenius cycle data from a good rational prime.

    Clearing denominators only changes the polynomial by a rational scalar,
    so it leaves its roots and factor degrees unchanged.  Requiring a unit
    leading coefficient and nonzero discriminant modulo ``prime`` proves good
    (in particular unramified) reduction before factorization over ``F_p``.
    """

    if prime <= 1 or not isprime(prime):
        raise WitnessError("Frobenius witness must be a rational prime")
    if len(poly.gens) != 1 or not poly.domain.is_QQ:
        raise WitnessError("Frobenius data require a univariate Q-polynomial")
    denominator = 1
    for coefficient in poly.all_coeffs():
        denominator = math.lcm(denominator, int(coefficient.q))
    integral = Poly(poly.as_expr() * denominator, poly.gens[0], domain="ZZ")
    if int(integral.LC()) % prime == 0:
        raise WitnessError("Frobenius prime divides the leading coefficient")
    discriminant = int(integral.discriminant())
    if discriminant == 0:
        raise WitnessError("polynomial is inseparable")
    if discriminant % prime == 0:
        raise WitnessError("Frobenius prime is ramified")
    _unit, factors = factor_list(integral.as_expr(), poly.gens[0], modulus=prime)
    degrees: list[int] = []
    for factor, multiplicity in factors:
        if multiplicity != 1:  # Guarded by the discriminant check, retained for clarity.
            raise WitnessError("reduction is not squarefree")
        degrees.append(Poly(factor, poly.gens[0], modulus=prime).degree())
    if not degrees:
        raise WitnessError("could not factor the reduction modulo the Frobenius prime")
    order = 1
    for degree in degrees:
        order = math.lcm(order, degree)
    return {"prime": prime, "factor_degrees": sorted(degrees), "frobenius_order": order}


def structured(obj: Mapping[str, Any], *, keys: Iterable[str] | None = None) -> Mapping[str, Any]:
    canon = canonicalize_object(obj)
    if canon["type"] != "structured_json" or not isinstance(canon["value"], Mapping):
        raise WitnessError("expected structured_json object")
    value = canon["value"]
    if keys is not None and set(value) != set(keys):
        raise WitnessError(f"structured_json keys must be exactly {sorted(keys)}")
    return value


def permutation_tuple(obj: Mapping[str, Any], *, length: int, degree: int) -> tuple[tuple[int, ...], ...]:
    canon = canonicalize_object(obj)
    if canon["type"] != "tuple" or len(canon["value"]) != length:
        raise WitnessError(f"expected a tagged tuple of exactly {length} permutations")
    result: list[tuple[int, ...]] = []
    for item in canon["value"]:
        if item["type"] != "permutation" or item["value"]["degree"] != degree:
            raise WitnessError(f"all tuple entries must be degree-{degree} permutations")
        result.append(tuple(item["value"]["images"]))
    return tuple(result)


def magma_fraction(value: Fraction) -> str:
    return str(value.numerator) if value.denominator == 1 else f"({value.numerator}/{value.denominator})"


def magma_q_expression(canon: Mapping[str, Any], *, variable: str = "X") -> str:
    parts: list[str] = []
    for term in canon["value"]["terms"]:
        c = magma_fraction(fraction(term["coefficient"]))
        e = term["exponent"]
        mono = "1" if e == 0 else variable if e == 1 else f"{variable}^{e}"
        parts.append(f"({c})*({mono})")
    return " + ".join(parts) or "0"


def magma_qt_expression(
    canon: Mapping[str, Any], *, t_variable: str = "T", x_variable: str = "X"
) -> str:
    """Render an exact ``Q[T,X]`` polynomial with caller-chosen variables.

    The optional names are needed when one verifier keeps a characteristic-zero
    function-field model and a separate integral model in the same Magma
    process.  They are names chosen by the evaluator, never submitter code.
    """

    parts: list[str] = []
    for term in canon["value"]["terms"]:
        c = magma_fraction(fraction(term["coefficient"]))
        tdeg, xdeg = term["exponents"]
        factors = [f"({c})"]
        if tdeg:
            factors.append(t_variable if tdeg == 1 else f"{t_variable}^{tdeg}")
        if xdeg:
            factors.append(x_variable if xdeg == 1 else f"{x_variable}^{xdeg}")
        parts.append("*".join(factors))
    return " + ".join(parts) or "0"


def magma_integral_qt_expression(
    canon: Mapping[str, Any], *, t_variable: str = "T", x_variable: str = "X"
) -> str:
    """Render an integral scalar multiple of an exact ``Q[T,X]`` model.

    Coercing a rational coefficient directly into ``Z[T,X]`` is invalid in
    Magma.  Clearing a common denominator preserves the function-field cover
    and every ramification place while permitting integral discriminants.
    """

    denominators = [fraction(term["coefficient"]).denominator for term in canon["value"]["terms"]]
    scale = math.lcm(*denominators) if denominators else 1
    parts: list[str] = []
    for term in canon["value"]["terms"]:
        coefficient = fraction(term["coefficient"])
        scalar = coefficient.numerator * (scale // coefficient.denominator)
        if scalar == 0:
            continue
        tdeg, xdeg = term["exponents"]
        factors = [f"({scalar})"]
        if tdeg:
            factors.append(t_variable if tdeg == 1 else f"{t_variable}^{tdeg}")
        if xdeg:
            factors.append(x_variable if xdeg == 1 else f"{x_variable}^{xdeg}")
        parts.append("*".join(factors))
    return " + ".join(parts) or "0"


def magma_permutation(images: Sequence[int], *, name: str = "S") -> str:
    return f"{name}![{','.join(str(i) for i in images)}]"


def _magma_command() -> tuple[str, ...]:
    configured = os.environ.get("IGPBENCH_MAGMA", "magma").strip()
    command = tuple(shlex.split(configured)) if configured else ("magma",)
    return command if "-b" in command else (*command, "-b")


def _magma_timeout() -> float:
    try:
        value = float(os.environ.get("IGPBENCH_MAGMA_TIMEOUT", "21600"))
    except ValueError:
        value = 21600.0
    return min(max(value, 1.0), 259200.0)


def magma_available() -> bool:
    """True when the configured Magma executable exists; no process is started."""

    command = _magma_command()
    return shutil.which(command[0]) is not None or Path(command[0]).is_file()


def magma_degree_cap() -> int:
    """``IGPBENCH_MAGMA_MAX_DEGREE``: the largest polynomial degree a Magma checkpoint accepts.

    Default ``DEFAULT_MAGMA_MAX_DEGREE`` (120).  Above the cap a Magma-backed
    verifier returns ``unsupported`` at once (``magma_degree_unsupported``)
    instead of starting a Galois computation that the installation cannot
    finish; ``igpbench catalog feasibility`` reports the resulting ``P_max``.
    """

    try:
        value = int(os.environ.get("IGPBENCH_MAGMA_MAX_DEGREE", DEFAULT_MAGMA_MAX_DEGREE))
    except ValueError:
        value = DEFAULT_MAGMA_MAX_DEGREE
    return max(1, value)


def magma_degree_unsupported(degree: int, *, what: str = "polynomial degree") -> VerificationResult | None:
    """The ``unsupported`` result for a degree above ``IGPBENCH_MAGMA_MAX_DEGREE``, else ``None``."""

    cap = magma_degree_cap()
    if degree > cap:
        return unsupported(
            f"{what} {degree} exceeds IGPBENCH_MAGMA_MAX_DEGREE={cap}; "
            "the Magma checkpoint is declared infeasible under this installation",
            degree=degree,
            magma_max_degree=cap,
            feasibility="declared_infeasible",
        )
    return None


def _trace_text(value: str | bytes | None) -> str:
    """Normalize subprocess diagnostic streams, including timeout payloads."""

    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _emit_magma_trace(
    *,
    label: str,
    command: Sequence[str],
    script: str,
    reason: str,
    timeout: float | None = None,
    returncode: int | None = None,
    stdout: str | bytes | None = None,
    stderr: str | bytes | None = None,
) -> None:
    """Write the complete failed CAS invocation to the evaluator's stderr.

    Slurm preserves stderr in the job's ``.err`` file.  Keep this at the
    verifier boundary rather than relying on callers to remember which command
    failed: calibration failures need the exact generated Magma program, both
    streams, and process status in one place.
    """

    print(f"===== IGPBench Magma trace BEGIN ({label}) =====", file=sys.stderr)
    print(f"reason: {reason}", file=sys.stderr)
    print(f"command: {shlex.join(command)}", file=sys.stderr)
    if timeout is not None:
        print(f"timeout_seconds: {timeout}", file=sys.stderr)
    if returncode is not None:
        print(f"returncode: {returncode}", file=sys.stderr)
    print("----- generated Magma program -----", file=sys.stderr)
    print(script, end="" if script.endswith("\n") else "\n", file=sys.stderr)
    print("----- Magma stdout -----", file=sys.stderr)
    stdout_text = _trace_text(stdout)
    print(stdout_text, end="" if stdout_text.endswith("\n") else "\n", file=sys.stderr)
    print("----- Magma stderr -----", file=sys.stderr)
    stderr_text = _trace_text(stderr)
    print(stderr_text, end="" if stderr_text.endswith("\n") else "\n", file=sys.stderr)
    print(f"===== IGPBench Magma trace END ({label}) =====", file=sys.stderr)


# ---------------------------------------------------------------------------
# GAP runner (evaluator-owned, same protocol as run_magma)
# ---------------------------------------------------------------------------

_GAP_CACHE: dict[str, "GapResult"] = {}
DATA_PREFIX = "IGPBENCH_DATA:"


@dataclass(frozen=True)
class GapResult:
    """Outcome of one GAP script: a status plus the ``IGPBENCH_DATA:`` lines."""

    status: VerificationStatus
    data: tuple[Any, ...]
    message: str | None
    stdout: str
    stderr: str

    @property
    def verified(self) -> bool:
        return self.status == VerificationStatus.VERIFIED


def _gap_command() -> tuple[str, ...]:
    configured = os.environ.get("IGPBENCH_GAP", "gap").strip()
    command = tuple(shlex.split(configured)) if configured else ("gap",)
    flags = tuple(flag for flag in ("-q", "-b", "--quitonbreak") if flag not in command)
    return (*command, *flags)


def _gap_timeout() -> float:
    try:
        value = float(os.environ.get("IGPBENCH_GAP_TIMEOUT", "3600"))
    except ValueError:
        value = 3600.0
    return min(max(value, 1.0), 86400.0)


def gap_available() -> bool:
    command = _gap_command()
    return shutil.which(command[0]) is not None or Path(command[0]).is_file()


def run_gap(script: str, *, label: str = "task") -> GapResult:
    """Run one GAP script and parse its result marker and data lines.

    The script must print exactly one ``IGPBENCH_RESULT:VERIFIED``,
    ``IGPBENCH_RESULT:NOT_VERIFIED`` or ``IGPBENCH_RESULT:UNSUPPORTED`` line
    and may print ``IGPBENCH_DATA:<json>`` lines, which are decoded with
    ``json.loads`` (a line that is not JSON is kept as a string).  Identical
    scripts are memoized per process.  A missing binary, a timeout or a
    missing marker gives ``UNSUPPORTED`` with the trace on stderr.
    """

    cached = _GAP_CACHE.get(script)
    if cached is not None:
        return cached
    command = _gap_command()
    timeout = _gap_timeout()
    if not gap_available():
        _emit_magma_trace(label=f"gap:{label}", command=command, script=script, reason="GAP executable is unavailable", timeout=timeout)
        return GapResult(VerificationStatus.UNSUPPORTED, (), "GAP is unavailable; set IGPBENCH_GAP to a working executable", "", "")
    body = script if script.endswith("\n") else script + "\n"
    if "QUIT;" not in body:
        body += "QUIT;\n"
    try:
        with tempfile.TemporaryDirectory(prefix=f"igpbench-gap-{label}-") as temporary:
            process = subprocess.run(command, input=body, text=True, capture_output=True, cwd=temporary, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        _emit_magma_trace(label=f"gap:{label}", command=command, script=script, reason="GAP exceeded its operational timeout", timeout=timeout, stdout=exc.stdout, stderr=exc.stderr)
        return GapResult(VerificationStatus.UNSUPPORTED, (), "GAP exceeded its operational timeout", "", "")
    except OSError as exc:
        _emit_magma_trace(label=f"gap:{label}", command=command, script=script, reason=f"GAP could not start: {exc}", timeout=timeout)
        return GapResult(VerificationStatus.UNSUPPORTED, (), f"GAP could not start: {exc}", "", "")
    output = f"{process.stdout}\n{process.stderr}"
    markers = [line.strip()[len(RESULT_PREFIX):].strip() for line in output.splitlines() if line.strip().startswith(RESULT_PREFIX)]
    data: list[Any] = []
    for line in output.splitlines():
        stripped = line.strip()
        if stripped.startswith(DATA_PREFIX):
            payload = stripped[len(DATA_PREFIX):].strip()
            try:
                data.append(json.loads(payload))
            except json.JSONDecodeError:
                data.append(payload)
    if len(markers) != 1:
        _emit_magma_trace(label=f"gap:{label}", command=command, script=script, reason="GAP did not emit exactly one IGPBench result marker", timeout=timeout, returncode=process.returncode, stdout=process.stdout, stderr=process.stderr)
        result = GapResult(VerificationStatus.UNSUPPORTED, tuple(data), f"GAP did not complete the verifier protocol (exit {process.returncode})", process.stdout, process.stderr)
    elif markers[0] == "VERIFIED":
        result = GapResult(VerificationStatus.VERIFIED, tuple(data), None, process.stdout, process.stderr)
    elif markers[0] == "NOT_VERIFIED":
        result = GapResult(VerificationStatus.NOT_VERIFIED, tuple(data), "exact GAP computation refuted the requested property", process.stdout, process.stderr)
    else:
        result = GapResult(VerificationStatus.UNSUPPORTED, tuple(data), "GAP reported UNSUPPORTED", process.stdout, process.stderr)
    _GAP_CACHE[script] = result
    return result


_MAGMA_VERSION: list[str | None] = []
_VERSION_PREFIX = "IGPBENCH_MAGMA_VERSION:"


def magma_version() -> str | None:
    """The configured Magma's version string, queried once per process."""

    if _MAGMA_VERSION:
        return _MAGMA_VERSION[0]
    version: str | None = None
    command = _magma_command()
    if shutil.which(command[0]) is not None or Path(command[0]).is_file():
        try:
            process = subprocess.run(
                command,
                input=f'a, b, c := GetVersion(); printf "{_VERSION_PREFIX}%o.%o.%o\\n", a, b, c; quit;\n',
                text=True,
                capture_output=True,
                timeout=120,
                check=False,
            )
            for line in f"{process.stdout}\n{process.stderr}".splitlines():
                if line.strip().startswith(_VERSION_PREFIX):
                    version = line.strip()[len(_VERSION_PREFIX):].strip()
                    break
        except (OSError, subprocess.TimeoutExpired):
            version = None
    _MAGMA_VERSION.append(version)
    return version


def _with_magma_version(result: VerificationResult) -> VerificationResult:
    version = magma_version()
    if version is None:
        return result
    details = {**dict(result.details or {}), "magma_version": version}
    return VerificationResult(result.status, result.message, details, certified_band=result.certified_band)


_UNCAUGHT_ERROR_PREFIXES = ("User error:", "Runtime error", "Internal error", "System error")


def _cut(line: str) -> str:
    return line if len(line) <= MAGMA_TAIL_CHARS else line[:MAGMA_TAIL_CHARS] + " ..."


def _tail_lines(value: str | bytes | None) -> tuple[str, ...]:
    """The last ``MAGMA_TAIL_LINES`` non-empty lines of a stream, each cut to ``MAGMA_TAIL_CHARS`` characters."""

    lines = [line.rstrip() for line in _trace_text(value).splitlines() if line.strip()]
    return tuple(_cut(line) for line in lines[-MAGMA_TAIL_LINES:])


@dataclass(frozen=True)
class MagmaOutput:
    """The protocol lines of one Magma run.

    ``markers`` are the ``IGPBENCH_RESULT:`` values in order; ``stage`` is the
    last ``IGPBENCH_STAGE:`` tag; ``reason`` the first ``IGPBENCH_REASON:``
    line (a precise refutation); ``error`` the first line of the caught error
    object (``IGPBENCH_ERROR:``); ``data`` the decoded ``IGPBENCH_DATA:``
    lines; ``uncaught`` the lines Magma prints for an error no handler caught
    (``User error:``, ``Runtime error``).  The tails are
    bounded excerpts of the two streams: a polynomial never reaches a message
    or a detail whole.
    """

    markers: tuple[str, ...]
    stage: str | None
    reason: str | None
    error: str | None
    data: tuple[Any, ...]
    uncaught: tuple[str, ...]
    stdout_tail: tuple[str, ...]
    stderr_tail: tuple[str, ...]

    @property
    def at_stage(self) -> str:
        return f" at stage '{self.stage}'" if self.stage else ""

    def failure_details(self, **extra: Any) -> dict[str, Any]:
        details: dict[str, Any] = {
            "stage_reached": self.stage,
            "stdout_tail": list(self.stdout_tail),
            "stderr_tail": list(self.stderr_tail),
        }
        if self.error:
            details["magma_error"] = self.error
        if self.uncaught:
            details["uncaught_errors"] = list(self.uncaught)
        details.update(extra)
        return details


def parse_magma_output(stdout: str | bytes | None, stderr: str | bytes | None) -> MagmaOutput:
    """Read the protocol lines of a Magma run from both streams."""

    markers: list[str] = []
    data: list[Any] = []
    uncaught: list[str] = []
    stage = reason = error = None
    for line in (_trace_text(stdout) + "\n" + _trace_text(stderr)).splitlines():
        stripped = line.strip()
        if stripped.startswith(RESULT_PREFIX):
            markers.append(stripped[len(RESULT_PREFIX):].strip())
        elif stripped.startswith(STAGE_PREFIX):
            stage = stripped[len(STAGE_PREFIX):].strip() or stage
        elif stripped.startswith(REASON_PREFIX):
            if reason is None:
                reason = _cut(stripped[len(REASON_PREFIX):].strip())
        elif stripped.startswith(ERROR_PREFIX):
            if error is None:
                error = _cut(stripped[len(ERROR_PREFIX):].strip())
        elif stripped.startswith(DATA_PREFIX):
            payload = stripped[len(DATA_PREFIX):].strip()
            try:
                data.append(json.loads(payload))
            except json.JSONDecodeError:
                data.append(payload)
        elif line.startswith(_UNCAUGHT_ERROR_PREFIXES) and len(uncaught) < MAGMA_TAIL_LINES:
            uncaught.append(_cut(line.rstrip()))
    return MagmaOutput(
        markers=tuple(markers),
        stage=stage,
        reason=reason,
        error=error,
        data=tuple(data),
        uncaught=tuple(uncaught),
        stdout_tail=_tail_lines(stdout),
        stderr_tail=_tail_lines(stderr),
    )


def run_magma(script: str, *, label: str = "task") -> VerificationResult:
    """Run one exact Magma certificate, memoizing identical verifier programs.

    Relational checkpoints intentionally re-prove component properties instead of
    trusting artifact provenance. Evaluation frequently routes the same exact
    component through several such theorems; process-local memoization avoids
    repeating an expensive proof-producing Galois computation without weakening
    the mathematical predicate.

    Protocol (``parse_magma_output``): the script prints exactly one
    ``IGPBENCH_RESULT:VERIFIED|NOT_VERIFIED|UNSUPPORTED`` line; a
    ``NOT_VERIFIED`` preceded by ``IGPBENCH_REASON:<text>`` becomes
    ``not_verified(<text>)``; ``IGPBENCH_STAGE:<tag>`` lines name the stage
    reached.  Every other outcome is an infrastructure failure and stays
    ``unsupported``: a missing or duplicated marker, an uncaught Magma error
    (a ``User error``/``Runtime error`` line, including the one-statement-at-
    a-time execution Magma falls into after a syntax error, which can print a
    stray marker), a timeout, or a missing executable.  The details of such a
    result carry ``stage_reached`` and the last ``MAGMA_TAIL_LINES`` lines of
    each stream, cut to ``MAGMA_TAIL_CHARS`` characters; the full script and
    streams go to the evaluator's stderr (``_emit_magma_trace``).
    """

    cached = _MAGMA_CACHE.get(script)
    if cached is not None:
        return cached
    command = _magma_command()
    timeout = _magma_timeout()
    if not magma_available():
        _emit_magma_trace(label=label, command=command, script=script, reason="Magma executable is unavailable", timeout=timeout)
        return unsupported("Magma is unavailable; set IGPBENCH_MAGMA to a working executable")
    try:
        with tempfile.TemporaryDirectory(prefix=f"igpbench-{label}-") as temporary:
            process = subprocess.run(
                command,
                input=script,
                text=True,
                capture_output=True,
                cwd=temporary,
                timeout=timeout,
                check=False,
            )
    except subprocess.TimeoutExpired as exc:
        output = parse_magma_output(exc.stdout, exc.stderr)
        _emit_magma_trace(
            label=label, command=command, script=script,
            reason=f"Magma verification exceeded its operational timeout{output.at_stage}",
            timeout=timeout, stdout=exc.stdout, stderr=exc.stderr,
        )
        return unsupported(
            f"Magma verification exceeded its operational timeout ({timeout:g} s){output.at_stage}",
            **output.failure_details(timeout_seconds=timeout),
        )
    except OSError as exc:
        _emit_magma_trace(label=label, command=command, script=script, reason=f"Magma could not start: {exc}", timeout=timeout)
        return unsupported(f"Magma could not start: {exc}")
    output = parse_magma_output(process.stdout, process.stderr)
    code = process.returncode
    marker = output.markers[0] if len(output.markers) == 1 else None
    if output.uncaught:
        reason = "Magma raised an uncaught error"
        result = unsupported(
            f"Magma raised an uncaught error (exit {code}){output.at_stage}: {output.uncaught[0]}",
            **output.failure_details(returncode=code),
        )
    elif not output.markers:
        reason = "Magma did not emit an IGPBench result marker"
        result = unsupported(
            f"Magma did not complete the verifier protocol (exit {code}){output.at_stage}: no result marker was printed",
            **output.failure_details(returncode=code),
        )
    elif marker is None:
        reason = "Magma emitted more than one IGPBench result marker"
        result = unsupported(
            f"Magma printed {len(output.markers)} result markers (exit {code}){output.at_stage}: {', '.join(output.markers)}",
            **output.failure_details(returncode=code),
        )
    elif marker == "VERIFIED":
        reason = None
        result = verified(**({"magma_data": list(output.data)} if output.data else {}))
    elif marker == "NOT_VERIFIED":
        reason = "Magma completed with NOT_VERIFIED"
        details: dict[str, Any] = {"stage_reached": output.stage}
        if output.data:
            details["magma_data"] = list(output.data)
        result = not_verified(output.reason or "exact Magma computation refuted the requested property", **details)
    elif marker == "UNSUPPORTED":
        reason = "Magma reported UNSUPPORTED"
        message = f"Magma could not complete a proof for this exact witness{output.at_stage}"
        if output.error:
            message += f": {output.error}"
        result = unsupported(message, **output.failure_details(returncode=code))
    else:
        reason = f"Magma emitted an unknown result marker {marker!r}"
        result = unsupported(
            f"Magma printed an unknown result marker {marker!r} (exit {code}){output.at_stage}",
            **output.failure_details(returncode=code),
        )
    if reason is not None:
        _emit_magma_trace(
            label=label, command=command, script=script, reason=reason, timeout=timeout,
            returncode=code, stdout=process.stdout, stderr=process.stderr,
        )
    result = _with_magma_version(result)
    _MAGMA_CACHE[script] = result
    return result


def run_certified_monodromy(data: Mapping[str, Any], *, label: str) -> VerificationResult:
    """Extract branch cycles from an exact equation using Sage/Arb tubes.

    This deliberately has a narrower input language than the public object
    protocol: callers pass evaluator-built rational coefficient arrays, not a
    script, filename, or numerical witness supplied by the evaluated model.
    An unavailable Sage installation or a failed interval inclusion is an
    operational ``UNSUPPORTED`` result and is never converted into a claimed
    monodromy tuple.  The same evaluator-owned runner also supports the
    ``sheet_map`` mode used by relational descent verifiers; that mode
    certifies a rational map's action on a labelled base fibre rather than
    returning branch permutations.
    """

    try:
        encoded = json.dumps(data, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        return unsupported(f"invalid certified-monodromy input: {exc}")
    cached = _MONODROMY_CACHE.get(encoded)
    if cached is not None:
        return cached
    configured = os.environ.get("IGPBENCH_SAGE", "sage").strip()
    command = tuple(shlex.split(configured)) if configured else ("sage",)
    if not command or (shutil.which(command[0]) is None and not Path(command[0]).is_file()):
        return unsupported("SageMath with Arb is unavailable; set IGPBENCH_SAGE to a working executable")
    script = Path(__file__).with_name("certified_monodromy_sage.py")
    if not script.is_file():  # Defensive packaging invariant.
        return unsupported("the evaluator-owned Sage monodromy helper is unavailable")
    try:
        with tempfile.TemporaryDirectory(prefix=f"igpbench-{label}-") as temporary:
            root = Path(temporary)
            source, output = root / "input.json", root / "output.json"
            source.write_text(encoded, encoding="utf-8")
            process = subprocess.run(
                (*command, "-python", str(script), "--input", str(source), "--output", str(output)),
                text=True,
                capture_output=True,
                cwd=root,
                timeout=_magma_timeout(),
                check=False,
            )
            if not output.is_file():
                return unsupported(
                    f"Sage/Arb monodromy helper did not return a certificate (exit {process.returncode}): "
                    f"{(process.stdout + process.stderr).strip()[-1200:]}"
                )
            payload = json.loads(output.read_text(encoding="utf-8"))
    except subprocess.TimeoutExpired:
        return unsupported("Sage/Arb monodromy certification exceeded its operational timeout")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return unsupported(f"Sage/Arb monodromy certification could not complete: {exc}")
    if process.returncode != 0 or not isinstance(payload, Mapping) or payload.get("status") != "verified":
        message = payload.get("message") if isinstance(payload, Mapping) else None
        return unsupported(f"Sage/Arb could not certify branch continuation: {message or 'no certificate'}")
    mode = data.get("mode", "monodromy")
    if mode not in {"monodromy", "sheet_map"}:
        return unsupported("Sage/Arb produced an unsupported certification mode")
    certificate_key = "sheet_map" if mode == "sheet_map" else "permutations"
    certificate = payload.get(certificate_key)
    degree = data.get("degree")
    if not isinstance(degree, int) or not isinstance(certificate, list):
        return unsupported("Sage/Arb produced a malformed monodromy certificate")
    if mode == "monodromy":
        valid = all(
            isinstance(permutation, list)
            and len(permutation) == degree
            and sorted(permutation) == list(range(1, degree + 1))
            for permutation in certificate
        )
    else:
        valid = len(certificate) == degree and sorted(certificate) == list(range(1, degree + 1))
    if not valid:
        return unsupported(f"Sage/Arb produced a malformed {certificate_key} certificate")
    details = payload.get("details") if isinstance(payload.get("details"), Mapping) else {}
    if mode == "monodromy":
        result = verified(permutations=certificate, certificate_route="arb_parametric_krawczyk", **details)
    else:
        result = verified(sheet_map=certificate, certificate_route="arb_base_fibre_sheet_map", **details)
    _MONODROMY_CACHE[encoded] = result
    return result


def run_certified_sheet_map(data: Mapping[str, Any], *, label: str) -> VerificationResult:
    """Certify the sheet permutation induced by an exact rational map.

    ``data`` uses the finite coefficient grammar consumed by
    ``certified_monodromy_sage.py`` and must contain source/target polynomial
    terms plus numerator/denominator terms for a map from the source fibre to
    the target fibre.  The helper proves the map is defined on the isolated
    source roots and that every image lies in exactly one isolated target root
    tube, so a submitted permutation cannot stand in for the map's actual
    action.
    """

    request = dict(data)
    request["mode"] = "sheet_map"
    return run_certified_monodromy(request, label=label)


def magma_stage(tag: str) -> str:
    """The Magma statement that marks the start of a verifier stage (``IGPBENCH_STAGE:<tag>``)."""

    if not re.fullmatch(r"[A-Za-z0-9_-]+", tag):
        raise ValueError(f"invalid Magma stage tag {tag!r}")
    return f'print "{STAGE_PREFIX}{tag}";'


def magma_refute(reason: str, *arguments: str) -> str:
    """Magma statements that report a precise refutation and stop.

    ``reason`` is a ``printf`` format whose ``%o`` placeholders are filled by
    the Magma expressions ``arguments``; the statements print one
    ``IGPBENCH_REASON:`` line, the ``NOT_VERIFIED`` marker, and quit.  The
    runner turns the reason into the ``not_verified`` message.
    """

    if '"' in reason or "\\" in reason or "\n" in reason:
        raise ValueError("a Magma refutation reason must not contain quotes, backslashes or newlines")
    filled = "".join(f", {argument}" for argument in arguments)
    return f'printf "{REASON_PREFIX}{reason}\\n"{filled}; print "{RESULT_PREFIX}NOT_VERIFIED"; quit;'


def _wrap_magma_boolean(body: str) -> str:
    """Wrap a verifier body in the protocol preamble and a handler that always prints a marker.

    ``SetColumns(0)`` switches off Magma's 80-column line wrapping, so every
    protocol line (``IGPBENCH_RESULT``, ``IGPBENCH_STAGE``, ``IGPBENCH_REASON``,
    ``IGPBENCH_ERROR``, ``IGPBENCH_DATA``) stays on one line.  The handler
    prints the ``UNSUPPORTED`` marker before any diagnostic and reads an error
    attribute only when it is assigned: Magma V2.29-9 raised "Attribute
    'Traceback' for this object is valid but not assigned" from an unguarded
    ``e`Traceback`` in the previous handler, so the marker was never printed
    (PSL2(17) pilot, level-17 Atkin family).  The handler stays flat: a ``try``
    nested in a ``catch`` is a syntax error in V2.26-5, and after a syntax
    error Magma executes the remaining lines one at a time.
    """

    return f"""SetColumns(0);
try
{body}
catch e
    print "{RESULT_PREFIX}UNSUPPORTED";
    print "IGPBENCH_DIAGNOSTIC:";
    if assigned e`Object then print "{ERROR_PREFIX}", e`Object; else print "{ERROR_PREFIX}<no error object>"; end if;
    if assigned e`Type then print "type:", e`Type; end if;
    if assigned e`Position then pos := Split(e`Position, "\\n"); if #pos ge 1 then print "position:", pos[1][1..Min(#pos[1], 160)]; end if; end if;
    if assigned e`Traceback then tb := Split(e`Traceback, "\\n"); if #tb ge 1 then print "traceback:", tb[1][1..Min(#tb[1], 160)]; end if; end if;
    quit;
end try;
quit;
"""


def target_group_expression(target: str) -> str:
    if target == "M11":
        return "TransitiveGroup(11,6)"
    if target == "M23":
        return "TransitiveGroup(23,5)"
    if target == "PSL2_13":
        return "PSL(2,13)"
    if target == "SL2_13":
        return "SL(2,13)"
    if target == "PGL2_19":
        return "PGL(2,19)"
    if target == "PSL2_19":
        return "PSL(2,19)"
    if target == "SL2_19":
        return "SL(2,19)"
    if target == "S24":
        return "Sym(24)"
    # Passport-agnostic tasks: any pinned action from the generic registry is
    # spelled out explicitly, so no Magma database identifier is needed.
    try:
        from tasks.generic.groups import group_spec
        return group_spec(target).magma_expression()
    except KeyError:
        pass
    raise WitnessError(f"unknown target group expression {target!r}")


def magma_integral_model(source: str | None = "f", target: str | None = "fZ") -> str:
    """Return Magma code for an integral polynomial with the same roots.

    Magma permits ``GaloisGroup`` on a polynomial over Q; the verifiers still
    clear coefficient denominators first, which changes neither the roots nor
    the splitting field and keeps the integral model explicit.
    Proof requirements belong to the caller of this normalization helper.
    """

    if (source is None) != (target is None):
        raise ValueError("source and target must either both be set or both be None")
    assignment = "" if source is None else f"{target} := IGPBenchIntegralModel({source});"
    return f"""
function IGPBenchIntegralModel(g)
    ZZ := Integers();
    PZ<Y> := PolynomialRing(ZZ);
    den := 1;
    for c in Coefficients(g) do
        den := Lcm(den, Denominator(c));
    end for;
    h := PZ!0;
    for i in [0..Degree(g)] do
        h +:= ZZ!(den * Coefficient(g, i)) * Y^i;
    end for;
    return h;
end function;
{assignment}
"""


def q_galois_verifier(
    obj: Mapping[str, Any],
    *,
    degree: int,
    target: str,
    require_irreducible: bool = True,
    require_totally_real: bool = False,
    require_square_discriminant: bool = False,
    certified_band: int | None = None,
    label: str = "qgal",
    max_terms: int = MAX_TERMS,
    max_coefficient_bits: int = MAX_COEFFICIENT_BITS,
    precheck_square_discriminant: bool = False,
    require_natural_action: bool = False,
    require_proof: bool = False,
) -> VerificationResult:
    try:
        canon, poly = q_polynomial(
            obj, max_terms=max_terms, max_coefficient_bits=max_coefficient_bits
        )
        if poly.degree() != degree:
            return not_verified(f"polynomial degree is {poly.degree()}, expected {degree}")
        capped = magma_degree_unsupported(degree, what="polynomial degree")
        if capped is not None:
            return capped
        if poly.discriminant() == 0:
            return not_verified("polynomial is inseparable")
        if require_irreducible and not poly.is_irreducible:
            return not_verified("polynomial is reducible over Q")
        if require_totally_real:
            real_count = int(poly.count_roots(-oo, oo))
            if real_count != degree:
                return not_verified(f"polynomial has {real_count} real roots, expected {degree}")
        if require_square_discriminant and precheck_square_discriminant:
            discriminant = Fraction(poly.discriminant())
            if not rational_square(discriminant):
                return not_verified("polynomial does not have a square discriminant")
        expression = magma_q_expression(canon)
        target_expr = target_group_expression(target)
        irreducible_check = (
            f"if not IsIrreducible(f) then {magma_refute('polynomial is reducible over Q')} end if;"
            if require_irreducible
            else ""
        )
        square_discriminant_check = (
            f"""disc := Discriminant(fZ);
if not IsSquare(disc) then {magma_refute('non-square discriminant excludes the requested alternating target action')} end if;"""
            if require_square_discriminant
            else ""
        )
        if require_natural_action:
            group_match = f"#G eq #H and IsConjugate(Sym({degree}),G,H)"
            mismatch = magma_refute(
                f"Galois group has order %o and is not conjugate in Sym({degree}) to the target {target} of order %o", "#G", "#H"
            )
        else:
            group_match = "#G eq #H and IsIsomorphic(G,H)"
            mismatch = magma_refute(f"Galois group has order %o, expected %o (target {target}, abstract isomorphism)", "#G", "#H")
        proof_check = (
            f'{magma_stage("galois_proof")}\n'
            f'if not GaloisProof(fZ, data) then print "{RESULT_PREFIX}UNSUPPORTED"; quit; end if;'
            if require_proof else ""
        )
        script = _wrap_magma_boolean(
            f"""
{magma_stage("parse_polynomial")}
Q := Rationals();
P<X> := PolynomialRing(Q);
f := {expression};
if Degree(f) ne {degree} then {magma_refute(f"polynomial degree is %o, expected {degree}", "Degree(f)")} end if;
if not IsSquarefree(f) then {magma_refute("polynomial is inseparable")} end if;
{irreducible_check}
{magma_stage("integral_model")}
{magma_integral_model()}
{square_discriminant_check}
{magma_stage("galois_group")}
G, roots, data := GaloisGroup(fZ);
{proof_check}
{magma_stage("group_match")}
H := {target_expr};
if {group_match} then
    print \"{RESULT_PREFIX}VERIFIED\";
else
    {mismatch}
end if;
"""
        )
        result = run_magma(script, label=label)
        if result.status == VerificationStatus.VERIFIED:
            return VerificationResult(result.status, result.message, result.details, certified_band=certified_band)
        return result
    except (WitnessError, TypeError, ValueError) as exc:
        return not_verified(f"invalid exact polynomial witness: {exc}")


def qt_galois_verifier(
    obj: Mapping[str, Any],
    *,
    degree: int,
    geometric_target: str,
    arithmetic_target: str | None = None,
    source_genus: int | None = None,
    certified_band: int | None = None,
    label: str = "qtgal",
    max_terms: int = MAX_TERMS,
    max_t_degree: int | None = None,
    max_coefficient_bits: int = MAX_COEFFICIENT_BITS,
    require_proof: bool = False,
) -> VerificationResult:
    try:
        canon, poly = qt_polynomial(
            obj,
            max_terms=max_terms,
            max_t_degree=max_t_degree,
            max_coefficient_bits=max_coefficient_bits,
        )
        if poly.degree() != degree:
            return not_verified(f"degree in X is {poly.degree()}, expected {degree}")
        capped = magma_degree_unsupported(degree, what="family X-degree")
        if capped is not None:
            return capped
        if poly.gcd(poly.diff()).degree() > 0:
            return not_verified("F is inseparable over Q(T)")
        expression = magma_qt_expression(canon)
        geom_expr = target_group_expression(geometric_target)
        arithmetic = ""
        if arithmetic_target is not None:
            arith_expr = target_group_expression(arithmetic_target)
            arith_call = (
                "GaloisGroup(f : ProofEffort := 100, ShortOK := false)"
                if require_proof else "GaloisGroup(f)"
            )
            arith_proof = (
                f'{magma_stage("arithmetic_galois_proof")}\n'
                f'if not GaloisProof(f, arith_data) then print "{RESULT_PREFIX}UNSUPPORTED"; quit; end if;'
                if require_proof else ""
            )
            arithmetic = f"""
{magma_stage("arithmetic_galois_group")}
Garith, arith_roots, arith_data := {arith_call};
{arith_proof}
Harith := {arith_expr};
if #Garith ne #Harith or not IsIsomorphic(Garith,Harith) then {magma_refute(f"arithmetic monodromy group over Q(T) has order %o, expected %o (target {arithmetic_target})", "#Garith", "#Harith")} end if;
"""
        geom_proof = (
            f'{magma_stage("geometric_galois_proof")}\n'
            f'if not GaloisProof(f, geom_data) then print "{RESULT_PREFIX}UNSUPPORTED"; quit; end if;'
            if require_proof else ""
        )
        genus = ""
        if source_genus is not None:
            genus = f"""
{magma_stage("genus")}
F<a> := FunctionField(f);
if Genus(F) ne {source_genus} then {magma_refute(f"source genus is %o, expected {source_genus}", "Genus(F)")} end if;
"""
        script = _wrap_magma_boolean(
            f"""
{magma_stage("parse_family")}
Q := Rationals();
Qt<T> := FunctionField(Q);
P<X> := PolynomialRing(Qt);
f := {expression};
if Degree(f) ne {degree} then {magma_refute(f"degree in X is %o, expected {degree}", "Degree(f)")} end if;
if not IsSquarefree(f) then {magma_refute("F is inseparable over Q(T)")} end if;
{magma_stage("geometric_galois_group")}
Ggeom, fixed, geom_data := GeometricGaloisGroup(f);
{geom_proof}
{magma_stage("geometric_group_match")}
Hgeom := {geom_expr};
if #Ggeom ne #Hgeom or not IsIsomorphic(Ggeom,Hgeom) then {magma_refute(f"geometric monodromy group has order %o, expected %o (target {geometric_target})", "#Ggeom", "#Hgeom")} end if;
{arithmetic}
{genus}
{magma_stage("done")}
print \"{RESULT_PREFIX}VERIFIED\";
"""
        )
        result = run_magma(script, label=label)
        if result.status == VerificationStatus.VERIFIED:
            return VerificationResult(result.status, result.message, result.details, certified_band=certified_band)
        return result
    except (WitnessError, TypeError, ValueError) as exc:
        return not_verified(f"invalid exact function-field witness: {exc}")


def qt_cover_branch_verifier(
    obj: Mapping[str, Any],
    *,
    degree: int,
    branch_profiles: Sequence[Sequence[int]],
    geometric_target: str,
    arithmetic_target: str | None = None,
    source_genus: int | None = None,
    certified_band: int | None = None,
    label: str = "qt-cover",
    max_terms: int = MAX_TERMS,
    max_t_degree: int | None = None,
    max_coefficient_bits: int = MAX_COEFFICIENT_BITS,
    require_proof: bool = False,
) -> VerificationResult:
    """Prove a function-field group statement and its full branch passport.

    Generic function-field monodromy alone cannot identify a submitted family
    with a submitted Nielsen system.  The evaluator therefore recomputes the
    ramification profiles at every discriminant/leading-coefficient place and
    at infinity, then compares their geometric multiset to the branch cycles.
    """

    try:
        canon, poly = qt_polynomial(
            obj,
            max_terms=max_terms,
            max_t_degree=max_t_degree,
            max_coefficient_bits=max_coefficient_bits,
        )
        if poly.degree() != degree:
            return not_verified(f"degree in X is {poly.degree()}, expected {degree}")
        capped = magma_degree_unsupported(degree, what="family X-degree")
        if capped is not None:
            return capped
        if poly.gcd(poly.diff()).degree() > 0:
            return not_verified("F is inseparable over Q(T)")
        profiles: list[tuple[int, ...]] = []
        for profile in branch_profiles:
            values = tuple(sorted((int(entry) for entry in profile), reverse=True))
            if not values or any(entry <= 0 for entry in values) or sum(values) != degree:
                raise WitnessError("branch profiles must be nonempty positive partitions of the cover degree")
            if values == (1,) * degree:
                raise WitnessError("branch-cycle data may not include an unramified identity profile")
            profiles.append(values)
        if not profiles:
            raise WitnessError("an exact cover certificate needs at least one ramified branch profile")

        expression = magma_qt_expression(canon)
        integral_expression = magma_integral_qt_expression(canon, t_variable="z", x_variable="Y")
        geom_expr = target_group_expression(geometric_target)
        arithmetic = ""
        if arithmetic_target is not None:
            arith_expr = target_group_expression(arithmetic_target)
            arith_call = (
                "GaloisGroup(f : ProofEffort := 100, ShortOK := false)"
                if require_proof else "GaloisGroup(f)"
            )
            arith_proof = (
                f'{magma_stage("arithmetic_galois_proof")}\n'
                f'if not GaloisProof(f, arith_data) then print "{RESULT_PREFIX}UNSUPPORTED"; quit; end if;'
                if require_proof else ""
            )
            arithmetic = f"""
{magma_stage("arithmetic_galois_group")}
Garith, arith_roots, arith_data := {arith_call};
{arith_proof}
Harith := {arith_expr};
if #Garith ne #Harith or not IsIsomorphic(Garith, Harith) then {magma_refute(f"arithmetic monodromy group over Q(T) has order %o, expected %o (target {arithmetic_target})", "#Garith", "#Harith")} end if;
"""
        geom_proof = (
            f'{magma_stage("geometric_galois_proof")}\n'
            f'if not GaloisProof(f, geom_data) then print "{RESULT_PREFIX}UNSUPPORTED"; quit; end if;'
            if require_proof else ""
        )
        genus = ""
        if source_genus is not None:
            genus = f"""
{magma_stage("genus")}
Fgen := FunctionField(f);
if Genus(Fgen) ne {source_genus} then {magma_refute(f"source genus is %o, expected {source_genus}", "Genus(Fgen)")} end if;
"""
        expected = "[ " + ", ".join(
            "[ " + ", ".join(str(entry) for entry in profile) + " ]" for profile in profiles
        ) + " ]"
        passport_mismatch = magma_refute(
            "ramification profiles of the cover %o (finite places and infinity) do not match the declared cycle types %o",
            "ProfileString(found)", "ProfileString(declared)",
        )
        script = _wrap_magma_boolean(
            f"""
{magma_stage("parse_family")}
Q := Rationals(); Qt<T> := FunctionField(Q); PX<X> := PolynomialRing(Qt);
f := {expression};
if Degree(f) ne {degree} then {magma_refute(f"degree in X is %o, expected {degree}", "Degree(f)")} end if;
if not IsSquarefree(f) then {magma_refute("F is inseparable over Q(T)")} end if;
{magma_stage("geometric_galois_group")}
Ggeom, geom_roots, geom_data := GeometricGaloisGroup(f);
{geom_proof}
{magma_stage("geometric_group_match")}
Hgeom := {geom_expr};
if #Ggeom ne #Hgeom or not IsIsomorphic(Ggeom, Hgeom) then {magma_refute(f"geometric monodromy group has order %o, expected %o (target {geometric_target})", "#Ggeom", "#Hgeom")} end if;
{arithmetic}
{genus}
{magma_stage("branch_passport")}
ZT<z> := PolynomialRing(Integers()); ZY<Y> := PolynomialRing(ZT);
fz := ZY!({integral_expression});
D := Discriminant(fz); lc := LeadingCoefficient(fz);
if D eq 0 then {magma_refute("F has zero discriminant in X (inseparable)")} end if;
CoverField := FunctionField(f);
function PlaceCycleType(E, P)
  dt := DecompositionType(E, P); ct := [];
  for entry in dt do for k in [1..entry[1]] do Append(~ct, entry[2]); end for; end for;
  return Reverse(Sort(ct));
end function;
function AsQt(r)
  return &+[ Qt | (Q!Coefficient(r, i))*T^i : i in [0..Degree(r)] ];
end function;
function ProfileString(seq)
  if #seq eq 0 then return "[]"; end if;
  return "[" cat Join([Sprint(ct) : ct in seq], "; ") cat "]";
end function;
identity := [1 : k in [1..{degree}]];
actual := [];
for item in Factorization(D*lc) do
  r := item[1];
  if Degree(r) ge 1 then
    ct := PlaceCycleType(CoverField, Zeros(AsQt(r))[1]);
    if ct ne identity then
      for k in [1..Degree(r)] do Append(~actual, ct); end for;
    end if;
  end if;
end for;
infinity := PlaceCycleType(CoverField, Poles(T)[1]);
if infinity ne identity then Append(~actual, infinity); end if;
expected := {expected};
found := actual; declared := expected;
if #actual ne #expected then {passport_mismatch} end if;
for profile in expected do
  index := Index(actual, profile);
  if index eq 0 then {passport_mismatch} end if;
  Remove(~actual, index);
end for;
if #actual ne 0 then {passport_mismatch} end if;
{magma_stage("done")}
print \"{RESULT_PREFIX}VERIFIED\";
"""
        )
        result = run_magma(script, label=label)
        if result.status == VerificationStatus.VERIFIED:
            return VerificationResult(
                result.status,
                result.message,
                {
                    **result.details,
                    "branch_passport_verified": True,
                    "branch_profile_count": len(profiles),
                },
                certified_band=certified_band,
            )
        return result
    except (WitnessError, TypeError, ValueError) as exc:
        return not_verified(f"invalid exact branch-cover certificate: {exc}")


def discriminant_value(obj: Mapping[str, Any]) -> int | Fraction:
    _, poly = q_polynomial(obj)
    value = poly.discriminant()
    if value == 0:
        raise WitnessError("discriminant is zero")
    return Fraction(int(value.p), int(value.q))


def rational_square(value: Fraction) -> bool:
    if value <= 0:
        return False
    rn = math.isqrt(value.numerator)
    rd = math.isqrt(value.denominator)
    return rn * rn == value.numerator and rd * rd == value.denominator


def same_square_class(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    return rational_square(discriminant_value(left) / discriminant_value(right))


def product_square_class_matches(
    first: Mapping[str, Any], second: Mapping[str, Any], target: Mapping[str, Any]
) -> bool:
    return rational_square(discriminant_value(first) * discriminant_value(second) / discriminant_value(target))


def multiply_q_polynomial_objects(objects: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    if not objects:
        raise WitnessError("at least one polynomial is required")
    X = symbols("X")
    product = Poly(1, X, domain="QQ")
    for obj in objects:
        _, poly = q_polynomial(obj)
        product *= poly
    terms = []
    for (exp,), coeff in product.terms():
        f = Fraction(int(coeff.p), int(coeff.q))
        coefficient = (
            {"type": "integer", "value": f.numerator}
            if f.denominator == 1
            else {"type": "rational", "value": {"numerator": f.numerator, "denominator": f.denominator}}
        )
        terms.append({"exponent": int(exp), "coefficient": coefficient})
    return canonicalize_object({"type": "polynomial", "value": {"coefficient_ring": "Q", "variable": "X", "terms": terms}})


def factor_q_polynomial_object(obj: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
    _, poly = q_polynomial(obj)
    unit, factors = factor_list(poly.as_expr(), *poly.gens)
    if unit == 0:
        raise WitnessError("zero polynomial is not a terminal witness")
    result: list[dict[str, Any]] = []
    X = poly.gens[0]
    for factor_expr, exponent in factors:
        factor = Poly(factor_expr, X, domain="QQ")
        for _ in range(exponent):
            terms = []
            for (e,), coeff in factor.terms():
                f = Fraction(int(coeff.p), int(coeff.q))
                coefficient = (
                    {"type": "integer", "value": f.numerator}
                    if f.denominator == 1
                    else {"type": "rational", "value": {"numerator": f.numerator, "denominator": f.denominator}}
                )
                terms.append({"exponent": int(e), "coefficient": coefficient})
            result.append(canonicalize_object({"type": "polynomial", "value": {"coefficient_ring": "Q", "variable": "X", "terms": terms}}))
    return tuple(result)


def _magma_algebraic_number_expression(obj: Mapping[str, Any], *, generator: str) -> str:
    """Render a canonical algebraic-number coordinate vector for Magma."""

    canon = canonicalize_object(obj)
    if canon["type"] not in {"algebraic_number", "field_element"}:
        raise WitnessError("expected an exact algebraic number or field element")
    terms: list[str] = []
    for exponent, coefficient in enumerate(canon["value"]["coefficients"]):
        value = fraction(coefficient)
        if not value:
            continue
        monomial = "1" if exponent == 0 else generator if exponent == 1 else f"{generator}^{exponent}"
        terms.append(f"({magma_fraction(value)})*({monomial})")
    return " + ".join(terms) or "0"


def _canonical_matrix(
    obj: Mapping[str, Any], *, rows: int, cols: int, description: str
) -> list[list[dict[str, Any]]]:
    canon = canonicalize_object(obj)
    if canon["type"] != "matrix":
        raise WitnessError(f"{description} must be a tagged matrix")
    value = canon["value"]
    if value["rows"] != rows or value["cols"] != cols:
        raise WitnessError(f"{description} must have shape {rows} by {cols}")
    return value["entries"]


def _magma_rational_matrix(entries: Sequence[Sequence[Mapping[str, Any]]]) -> str:
    flat = [magma_fraction(fraction(entry)) for row in entries for entry in row]
    if not flat:
        return "[]"
    return ", ".join(flat)


def _same_number_field_presentation(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    """Exact equality of the public number-field presentation, not isomorphism."""

    return canonicalize_object(left) == canonicalize_object(right)


def crespo_lift_verifier(
    obj: Mapping[str, Any],
    *,
    ell: int,
    certified_band: int,
    label: str,
) -> VerificationResult:
    """Verify the exact trace-form package used by Crespo's lift theorem.

    The package is deliberately presentation-explicit.  ``normal_field`` has
    the projective group order, contains every displayed root of ``stem``, and
    therefore is the certified splitting field once the exact Galois group has
    been proved.  This avoids trusting a claimed normal closure or a claimed
    embedding matrix: every entry of that matrix and ``gamma`` is recomputed in
    the submitted number fields by Magma.

    A degree-1092/3420 normal-field presentation is expensive, but it is a
    faithful executable form of the mathematical statement.  A CAS failure is
    reported as ``unsupported`` by the shared runner, never as a mathematical
    refutation.
    """

    if ell not in {13, 19}:
        raise ValueError("Crespo verifier only supports ell=13 or 19")
    degree = ell + 1
    target = f"PSL2_{ell}"
    projective_order = 1_092 if ell == 13 else 3_420
    try:
        data = structured(
            obj,
            keys=(
                "basis",
                "embedding_images",
                "embedding_matrix",
                "gamma",
                "isometry",
                "normal_field",
                "stem",
                "trace_matrix",
            ),
        )
        stem_canon, stem = q_polynomial(data["stem"])
        if stem.degree() != degree or not stem.is_irreducible or stem.discriminant() == 0:
            return not_verified(f"Crespo package requires a separable irreducible degree-{degree} stem")
        if stem.LC() != 1:
            return not_verified("Crespo package stem must be monic to identify its number-field generator")
        if int(stem.count_roots(-oo, oo)) != degree:
            return not_verified("Crespo lift requires a totally real projective stem")

        normal_field = canonicalize_object(data["normal_field"])
        if normal_field["type"] not in {"number_field", "field_presentation"}:
            return not_verified("normal_field must be a tagged number_field or field_presentation")
        normal_defining = normal_field["value"]["defining_polynomial"]
        _normal_canon, normal_poly = q_polynomial(
            normal_defining, variable=normal_defining["value"]["variable"]
        )
        if normal_poly.degree() != projective_order:
            return not_verified(
                "normal_field has the wrong degree for the projective splitting field",
                expected_degree=projective_order,
                actual_degree=normal_poly.degree(),
            )

        basis_canon = canonicalize_object(data["basis"])
        if basis_canon["type"] not in {"sequence", "tuple"} or len(basis_canon["value"]) != degree:
            return not_verified(f"basis must be a tagged sequence or tuple of exactly {degree} elements")
        basis = basis_canon["value"]
        stem_field: Mapping[str, Any] | None = None
        for item in basis:
            if item["type"] != "algebraic_number":
                return not_verified("basis entries must be exact algebraic numbers")
            field = item["value"]["field"]
            defining = field["value"]["defining_polynomial"]
            if defining != stem_canon:
                return not_verified("basis field must be the monic number field defined by stem")
            if stem_field is None:
                stem_field = field
            elif not _same_number_field_presentation(stem_field, field):
                return not_verified("all basis entries must use one exact stem-field presentation")
        assert stem_field is not None  # guarded by the exact length check

        images_canon = canonicalize_object(data["embedding_images"])
        if images_canon["type"] not in {"sequence", "tuple"} or len(images_canon["value"]) != degree:
            return not_verified(f"embedding_images must contain exactly {degree} images of the stem generator")
        images = images_canon["value"]
        for image in images:
            if image["type"] not in {"algebraic_number", "field_element"} or not _same_number_field_presentation(
                image["value"]["field"], normal_field
            ):
                return not_verified("embedding_images must be algebraic numbers in normal_field")

        trace_entries = _canonical_matrix(data["trace_matrix"], rows=degree, cols=degree, description="trace_matrix")
        isometry_entries = _canonical_matrix(data["isometry"], rows=degree, cols=degree, description="isometry")
        for matrix_name, entries in (("trace_matrix", trace_entries), ("isometry", isometry_entries)):
            if any(entry["type"] not in {"integer", "rational"} for row in entries for entry in row):
                return not_verified(f"{matrix_name} must have rational entries")

        embedding_entries = _canonical_matrix(
            data["embedding_matrix"], rows=degree, cols=degree, description="embedding_matrix"
        )
        for entry in (entry for row in embedding_entries for entry in row):
            if entry["type"] not in {"algebraic_number", "field_element"} or not _same_number_field_presentation(
                entry["value"]["field"], normal_field
            ):
                return not_verified("embedding_matrix entries must be algebraic numbers in normal_field")
        gamma = canonicalize_object(data["gamma"])
        if gamma["type"] not in {"algebraic_number", "field_element"} or not _same_number_field_presentation(
            gamma["value"]["field"], normal_field
        ):
            return not_verified("gamma must be an exact algebraic number in normal_field")

        stem_expression = magma_q_expression(stem_canon)
        normal_expression = magma_q_expression(normal_defining, variable="Y")
        basis_polynomials = ", ".join(
            _magma_algebraic_number_expression(item, generator="X") for item in basis
        )
        image_expressions = ", ".join(
            _magma_algebraic_number_expression(item, generator="b") for item in images
        )
        expected_embedding = ", ".join(
            _magma_algebraic_number_expression(item, generator="b")
            for row in embedding_entries
            for item in row
        )
        gamma_expression = _magma_algebraic_number_expression(gamma, generator="b")
        trace_expression = _magma_rational_matrix(trace_entries)
        isometry_expression = _magma_rational_matrix(isometry_entries)
        target_expression = target_group_expression(target)
        script = _wrap_magma_boolean(
            f"""
Q := Rationals();
R<X> := PolynomialRing(Q);
f := {stem_expression};
if Degree(f) ne {degree} or not IsIrreducible(f) or not IsSquarefree(f) then print \"{RESULT_PREFIX}NOT_VERIFIED\"; quit; end if;
{magma_integral_model()}
G, roots, gdata := GaloisGroup(fZ);
Target := {target_expression};
if #G ne #Target or not IsIsomorphic(G, Target) then print \"{RESULT_PREFIX}NOT_VERIFIED\"; quit; end if;
K<a> := NumberField(f);
RN<Y> := PolynomialRing(Q);
npoly := {normal_expression};
if not IsIrreducible(npoly) then print "{RESULT_PREFIX}NOT_VERIFIED"; quit; end if;
N<b> := NumberField(npoly);
if Degree(N) ne {projective_order} then print \"{RESULT_PREFIX}NOT_VERIFIED\"; quit; end if;
basis_polynomials := [ {basis_polynomials} ];
basis := [K!h : h in basis_polynomials];
images := [ {image_expressions} ];
for i in [1..{degree}] do
    if Evaluate(f, images[i]) ne 0 then print \"{RESULT_PREFIX}NOT_VERIFIED\"; quit; end if;
    for j in [i+1..{degree}] do
        if images[i] eq images[j] then print \"{RESULT_PREFIX}NOT_VERIFIED\"; quit; end if;
    end for;
end for;
Tgiven := Matrix(Q, {degree}, {degree}, [ {trace_expression} ]);
Tactual := Matrix(Q, {degree}, {degree}, [Trace(basis[i]*basis[j]) : i,j in [1..{degree}]]);
if Tgiven ne Tactual then print \"{RESULT_PREFIX}NOT_VERIFIED\"; quit; end if;
P := Matrix(Q, {degree}, {degree}, [ {isometry_expression} ]);
if Transpose(P)*Tgiven*P ne IdentityMatrix(Q, {degree}) then print \"{RESULT_PREFIX}NOT_VERIFIED\"; quit; end if;
Mgiven := Matrix(N, {degree}, {degree}, [ {expected_embedding} ]);
Mactual := Matrix(N, {degree}, {degree}, [Evaluate(basis_polynomials[j], images[i]) : i,j in [1..{degree}]]);
if Mgiven ne Mactual then print \"{RESULT_PREFIX}NOT_VERIFIED\"; quit; end if;
gamma := N!({gamma_expression});
if gamma eq 0 then print \"{RESULT_PREFIX}NOT_VERIFIED\"; quit; end if;
PN := Matrix(N, {degree}, {degree}, [N!q : q in Eltseq(P)]);
if gamma ne Determinant(Mactual*PN + IdentityMatrix(N, {degree})) then print \"{RESULT_PREFIX}NOT_VERIFIED\"; quit; end if;
print \"{RESULT_PREFIX}VERIFIED\";
"""
        )
        result = run_magma(script, label=label)
        if result.status == VerificationStatus.VERIFIED:
            # Crespo's trace-form construction supplies a particular double
            # cover; it does not discharge the local obstruction to a *proper*
            # nonsplit lift.  Re-prove Böge's criterion from the submitted stem
            # so the advertised SL2 conclusion never rests on matrix shape.
            # Run this after the package self-check so failures name the first
            # invalid mathematical object, and let the shared runner memoize
            # repeated exact Galois computations.
            boge_result = boge_projective_verifier(
                stem_canon, ell=ell, certified_band=certified_band, label=f"{label}-boge"
            )
            if boge_result.status != VerificationStatus.VERIFIED:
                return boge_result
            return VerificationResult(
                VerificationStatus.VERIFIED,
                details={
                    "certificate_route": "exact_crespo_trace_form",
                    "projective_group": target,
                    "normal_field_degree": projective_order,
                    "gamma_nonzero": True,
                    "boge_proper_lift_obstruction": "discharged",
                },
                certified_band=certified_band,
            )
        return result
    except (WitnessError, TypeError, ValueError) as exc:
        return not_verified(f"invalid Crespo lift package: {exc}")


def _perm_from_block_map(blocks: int, width: int, mapping: Sequence[int], offset: int = 0, total: int | None = None) -> list[int]:
    n = total or offset + blocks * width
    images = list(range(1, n + 1))
    for block in range(blocks):
        target = mapping[block]
        for j in range(width):
            images[offset + block * width + j] = offset + target * width + j + 1
    return images


def _within_block_cycle(blocks: int, width: int, block: int, shift: int, offset: int = 0, total: int | None = None) -> list[int]:
    n = total or offset + blocks * width
    images = list(range(1, n + 1))
    for j in range(width):
        images[offset + block * width + j] = offset + block * width + ((j + shift) % width) + 1
    return images


def _compose_images(left: Sequence[int], right: Sequence[int]) -> list[int]:
    return [left[right[i] - 1] for i in range(len(left))]


def _inverse_images(p: Sequence[int]) -> list[int]:
    inv = [0] * len(p)
    for i, image in enumerate(p, start=1):
        inv[image - 1] = i
    return inv


def _identity(n: int) -> list[int]:
    return list(range(1, n + 1))


def _block_three_cycle(blocks: int, a: int, b: int, c: int, *, width: int, offset: int, total: int) -> list[int]:
    m = list(range(blocks))
    m[a], m[b], m[c] = b, c, a
    return _perm_from_block_map(blocks, width, m, offset, total)


def _block_transposition(blocks: int, a: int, b: int, *, width: int, offset: int, total: int) -> list[int]:
    m = list(range(blocks))
    m[a], m[b] = b, a
    return _perm_from_block_map(blocks, width, m, offset, total)


def w8_generator_images(*, total: int = 24, offset: int = 0) -> list[list[int]]:
    gens: list[list[int]] = []
    # Augmentation C3^7: twist block i and the last block oppositely.
    for i in range(7):
        a = _within_block_cycle(8, 3, i, 1, offset, total)
        b = _within_block_cycle(8, 3, 7, 2, offset, total)
        gens.append(_compose_images(a, b))
    # A8 block permutations plus one odd block swap generate S8.
    for i in range(2, 8):
        gens.append(_block_three_cycle(8, 0, 1, i, width=3, offset=offset, total=total))
    gens.append(_block_transposition(8, 0, 1, width=3, offset=offset, total=total))
    return gens


def edge_orientation_generator_images(*, total: int = 24, offset: int = 0) -> list[list[int]]:
    gens: list[list[int]] = []
    # C2^11 with even total edge orientation.
    for i in range(11):
        a = _within_block_cycle(12, 2, i, 1, offset, total)
        b = _within_block_cycle(12, 2, 11, 1, offset, total)
        gens.append(_compose_images(a, b))
    for i in range(2, 12):
        gens.append(_block_three_cycle(12, 0, 1, i, width=2, offset=offset, total=total))
    gens.append(_block_transposition(12, 0, 1, width=2, offset=offset, total=total))
    return gens


def magma_target_w8(name: str = "H") -> str:
    gens = w8_generator_images()
    entries = ",\n".join(magma_permutation(g, name="S") for g in gens)
    return f"S := Sym(24);\n{name} := sub<S | {entries}>;"


def magma_target_r3(name: str = "H") -> str:
    total = 48
    gens: list[list[int]] = []
    # Orientation kernels and even permutation kernels independently.
    for i in range(7):
        a = _within_block_cycle(8, 3, i, 1, 0, total)
        b = _within_block_cycle(8, 3, 7, 2, 0, total)
        gens.append(_compose_images(a, b))
    for i in range(11):
        a = _within_block_cycle(12, 2, i, 1, 24, total)
        b = _within_block_cycle(12, 2, 11, 1, 24, total)
        gens.append(_compose_images(a, b))
    for i in range(2, 8):
        gens.append(_block_three_cycle(8, 0, 1, i, width=3, offset=0, total=total))
    for i in range(2, 12):
        gens.append(_block_three_cycle(12, 0, 1, i, width=2, offset=24, total=total))
    odd_corner = _block_transposition(8, 0, 1, width=3, offset=0, total=total)
    odd_edge = _block_transposition(12, 0, 1, width=2, offset=24, total=total)
    gens.append(_compose_images(odd_corner, odd_edge))
    entries = ",\n".join(magma_permutation(g, name="S") for g in gens)
    return f"S := Sym(48);\n{name} := sub<S | {entries}>;"


def custom_q_group_verifier(
    obj: Mapping[str, Any],
    *,
    degree: int,
    target_builder: Callable[[str], str],
    require_irreducible: bool = False,
    certified_band: int | None = None,
    label: str,
) -> VerificationResult:
    try:
        canon, poly = q_polynomial(obj)
        if poly.degree() != degree:
            return not_verified(f"expected a separable degree-{degree} polynomial")
        capped = magma_degree_unsupported(degree, what="polynomial degree")
        if capped is not None:
            return capped
        if poly.discriminant() == 0:
            return not_verified(f"expected a separable degree-{degree} polynomial")
        if require_irreducible and not poly.is_irreducible:
            return not_verified("polynomial is reducible over Q")
        expression = magma_q_expression(canon)
        builder = target_builder("Target")
        irreducible_check = (
            f"if not IsIrreducible(f) then {magma_refute('polynomial is reducible over Q')} end if;"
            if require_irreducible
            else ""
        )
        script = _wrap_magma_boolean(
            f"""
{magma_stage("parse_polynomial")}
Q := Rationals(); P<X> := PolynomialRing(Q); f := {expression};
if Degree(f) ne {degree} then {magma_refute(f"polynomial degree is %o, expected {degree}", "Degree(f)")} end if;
if not IsSquarefree(f) then {magma_refute("polynomial is inseparable")} end if;
{irreducible_check}
{magma_stage("integral_model")}
{magma_integral_model()}
{magma_stage("galois_group")}
G, roots, data := GaloisGroup(fZ);
{magma_stage("group_match")}
{builder}
if #G eq #Target and IsIsomorphic(G,Target) then print \"{RESULT_PREFIX}VERIFIED\"; else {magma_refute("Galois group has order %o, expected %o (custom target)", "#G", "#Target")} end if;
"""
        )
        result = run_magma(script, label=label)
        if result.status == VerificationStatus.VERIFIED:
            return VerificationResult(result.status, result.message, result.details, certified_band=certified_band)
        return result
    except (WitnessError, TypeError, ValueError) as exc:
        return not_verified(f"invalid exact polynomial witness: {exc}")


def boge_projective_verifier(
    obj: Mapping[str, Any], *, ell: int, certified_band: int, label: str
) -> VerificationResult:
    """Exact implementation of the stem-field/Böge route from the task spec.

    The polynomial alone is sufficient input.  Magma certifies the projective
    Galois group.  The verifier computes the maximal order and every odd ramified
    prime.  For each stem decomposition it enumerates subgroup pairs I normal D
    in the *certified natural permutation group* whose orbit data agree with the
    prime decomposition.  Böge is accepted only when all compatible pairs give
    the same closure invariants (e,f), and those invariants obey the parity rule.
    """

    if ell not in {13, 19}:
        raise ValueError("Böge verifier only supports ell=13 or 19")
    degree = ell + 1
    target = f"PSL2_{ell}"
    try:
        canon, poly = q_polynomial(obj)
        if poly.degree() != degree or not poly.is_irreducible or poly.discriminant() == 0:
            return not_verified(f"expected a separable irreducible degree-{degree} projective stem polynomial")
        if int(poly.count_roots(-oo, oo)) != degree:
            return not_verified("Böge route requires a totally real projective stem field")
        expr = magma_q_expression(canon)
        target_expr = target_group_expression(target)
        script = _wrap_magma_boolean(
            f"""
Q := Rationals(); P<X> := PolynomialRing(Q); f := {expr};
if not IsIrreducible(f) then print \"{RESULT_PREFIX}NOT_VERIFIED\"; quit; end if;
{magma_integral_model()}
G, roots, gdata := GaloisGroup(fZ);
Target := {target_expr};
if #G ne #Target or not IsIsomorphic(G,Target) then print \"{RESULT_PREFIX}NOT_VERIFIED\"; quit; end if;
K<a> := NumberField(f); O := MaximalOrder(K); dK := Abs(Discriminant(O));
ram := [p[1] : p in Factorization(dK) | p[1] ne 2];
subsG := Subgroups(G);
for q in ram do
    fac := Factorization(q*O);
    stem := Sort([ <t[2], InertiaDegree(t[1])> : t in fac ]);
    possible := {{}};
    for drec in subsG do
        D := drec`subgroup;
        for irec in Subgroups(D) do
            I := irec`subgroup;
            if not IsNormal(D,I) then continue; end if;
            orbitdata := [];
            ok := true;
            for OD in Orbits(D) do
                omega := Rep(OD);
                eO := #Orbit(I,omega);
                if (#OD mod eO) ne 0 then ok := false; break; end if;
                Append(~orbitdata, <eO, #OD div eO>);
            end for;
            if ok and Sort(orbitdata) eq stem then
                Include(~possible, <#I, #D div #I>);
            end if;
        end for;
    end for;
    if #possible ne 1 then print \"{RESULT_PREFIX}UNSUPPORTED\"; quit; end if;
    ef := Rep(possible); e := ef[1]; rf := ef[2];
    if IsEven(e) then
        condition := IsOdd(rf) eq ((q mod 4) eq 1);
        if not condition then print \"{RESULT_PREFIX}NOT_VERIFIED\"; quit; end if;
    end if;
end for;
print \"{RESULT_PREFIX}VERIFIED\";
"""
        )
        result = run_magma(script, label=label)
        if result.status == VerificationStatus.VERIFIED:
            return VerificationResult(result.status, result.message, result.details, certified_band=certified_band)
        return result
    except (WitnessError, TypeError, ValueError) as exc:
        return not_verified(f"invalid Böge stem witness: {exc}")
