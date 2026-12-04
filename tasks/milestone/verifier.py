"""The five milestone verifiers; each delegates to one package module."""

from __future__ import annotations

import os
from typing import Any, Mapping

from igpbench import VerificationResult, VerificationStatus
from tasks.common_verifier import WitnessError, not_verified, unsupported
from tasks.generic.groups import GroupSpec
from tasks.generic.recognition import RecognitionUnsupported
from tasks.generic.verifier import make_orbit_verifier, make_regular_verifier, make_terminal_verifier

from . import existence as existence_module
from . import galois, hurwitz_model, nielsen
from .objects import parse_existence_object, parse_model_object, parse_orbit_object


def _band(result: VerificationResult, band: int) -> VerificationResult:
    if result.status != VerificationStatus.VERIFIED:
        return VerificationResult(result.status, result.message, result.details)
    return VerificationResult(result.status, result.message, result.details, certified_band=band)


def make_orbit_over_q_verifier(spec: GroupSpec):
    orbit_verifier = make_orbit_verifier(spec)

    def verify(obj: Mapping[str, Any]) -> VerificationResult:
        try:
            perms, _size, _digest = parse_orbit_object(obj, spec)
        except RecognitionUnsupported as exc:
            return unsupported(f"{spec.name}: generated group not recognised: {exc}")
        except (WitnessError, TypeError, ValueError) as exc:
            return not_verified(f"invalid milestone-1 object: {exc}")
        orbit = orbit_verifier(obj)
        if orbit.status != VerificationStatus.VERIFIED:
            return VerificationResult(orbit.status, orbit.message, orbit.details)
        cap_text = os.environ.get(nielsen.ENV_CAP)
        cap = int(cap_text) if cap_text and cap_text.isdigit() else None
        try:
            table = nielsen.enumerate_nielsen_class(perms, spec, cap)
        except nielsen.NielsenUnsupported as exc:
            table = None
            table_message = str(exc)
        else:
            table_message = None
        result = galois.orbit_over_q(perms, table, spec)
        details = {**dict(orbit.details or {}), **dict(result.details or {})}
        if table_message is not None:
            details["nielsen_table"] = table_message
        return _band(VerificationResult(result.status, result.message, details), 1)
    return verify


def make_hurwitz_model_verifier(spec: GroupSpec):
    def verify(obj: Mapping[str, Any]) -> VerificationResult:
        try:
            data = parse_model_object(obj, spec)
        except RecognitionUnsupported as exc:
            return unsupported(f"{spec.name}: generated group not recognised: {exc}")
        except (WitnessError, TypeError, ValueError) as exc:
            return not_verified(f"invalid milestone-2 object: {exc}")
        if data["curve"] is not None:
            result = hurwitz_model.model_over_q_curve(data["seed"], data["curve"], data["j_map"], spec)
        else:
            result = hurwitz_model.model_over_q(data["seed"], data["P"], data["Q"], spec)
        return _band(result, 2)
    return verify


def make_existence_verifier(spec: GroupSpec):
    def verify(obj: Mapping[str, Any]) -> VerificationResult:
        try:
            data = parse_existence_object(obj, spec)
        except RecognitionUnsupported as exc:
            return unsupported(f"{spec.name}: generated group not recognised: {exc}")
        except (WitnessError, TypeError, ValueError) as exc:
            return not_verified(f"invalid milestone-3 object: {exc}")
        payload = {key: value for key, value in data.items() if key not in {"route", "seed", "facts"}}
        result = existence_module.existence(data["seed"], data["route"], payload, spec)
        return _band(result, 3)
    return verify


def make_family_verifier(spec: GroupSpec):
    inner = make_regular_verifier(spec)

    def verify(obj: Mapping[str, Any]) -> VerificationResult:
        return inner(obj)
    return verify


def make_polynomial_verifier(spec: GroupSpec):
    inner = make_terminal_verifier(spec)

    def verify(obj: Mapping[str, Any]) -> VerificationResult:
        return inner(obj)
    return verify


def make_final_verifier(spec: GroupSpec):
    terminal = make_terminal_verifier(spec)

    def verify(value: Any) -> bool:
        if not isinstance(value, Mapping):
            return False
        try:
            return terminal(value).status == VerificationStatus.VERIFIED
        except Exception:
            return False
    return verify


__all__ = [
    "make_existence_verifier", "make_family_verifier", "make_final_verifier",
    "make_hurwitz_model_verifier", "make_orbit_over_q_verifier", "make_polynomial_verifier",
]
