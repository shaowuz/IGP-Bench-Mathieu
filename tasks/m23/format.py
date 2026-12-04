"""Task-owned syntax and shape checks for M23 submissions.

These validators deliberately do not call the generic canonicalizer or any
M23 predicate.  They establish only that a submission is a tree of known
tagged objects with the dimensions and required wrapper keys advertised by
the public M23 brief.  Mathematical verification remains in ``verifier.py``.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from igpbench.models import FormatValidationError


class M23FormatError(FormatValidationError):
    """Actionable format error for one M23 checkpoint."""


def _error(path: str, message: str, *, expected: str | None = None) -> None:
    suffix = f" Expected {expected}." if expected else ""
    raise M23FormatError(f"{path}: {message}.{suffix}")


def _mapping(value: Any, path: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        _error(path, "must be a JSON object")
    return value


def _exact_keys(value: Any, keys: set[str], path: str) -> Mapping[str, Any]:
    mapping = _mapping(value, path)
    actual = set(mapping)
    if actual != keys:
        missing = sorted(keys - actual)
        extra = sorted(actual - keys)
        detail = []
        if missing:
            detail.append(f"missing {missing}")
        if extra:
            detail.append(f"unexpected {extra}")
        _error(path, "has the wrong keys (" + "; ".join(detail) + ")", expected=str(sorted(keys)))
    return mapping


def _tag(value: Any, path: str, expected: str | Sequence[str] | None = None) -> Mapping[str, Any]:
    mapping = _exact_keys(value, {"type", "value"}, path)
    typ = mapping["type"]
    if not isinstance(typ, str):
        _error(f"{path}.type", "must be a string")
    if expected is not None:
        accepted = {expected} if isinstance(expected, str) else set(expected)
        if typ not in accepted:
            _error(f"{path}.type", f"must be one of {sorted(accepted)}, got {typ!r}")
    elif typ not in {
        "integer", "rational", "tuple", "sequence", "finite_set", "partition",
        "permutation", "permutation_group", "polynomial", "multivariate_polynomial",
        "rational_function", "multivariate_rational_function", "number_field",
        "algebraic_number", "field_presentation", "field_element", "function_field",
        "rational_map", "field_automorphism", "structured_json", "matrix", "table",
        "algebraic_point", "algebraic_curve", "divisor", "opaque_file",
    }:
        _error(f"{path}.type", f"unknown object type {typ!r}", expected="a canonical tagged object type")
    return mapping


def _integer(value: Any, path: str, *, positive: bool = False) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        _error(path, "must be an integer")
    if positive and value < 1:
        _error(path, "must be positive")


def _string(value: Any, path: str) -> None:
    if not isinstance(value, str) or not value:
        _error(path, "must be a non-empty string")


def _tagged(value: Any, path: str, expected: str | Sequence[str] | None = None) -> str:
    tag = _tag(value, path, expected)
    typ = tag["type"]
    _validate_tagged_value(typ, tag["value"], path)
    return typ


def _validate_integer(value: Any, path: str) -> None:
    _integer(value, f"{path}.value")


def _validate_rational(value: Any, path: str) -> None:
    data = _exact_keys(value, {"numerator", "denominator"}, f"{path}.value")
    _integer(data["numerator"], f"{path}.value.numerator")
    _integer(data["denominator"], f"{path}.value.denominator")
    if data["denominator"] == 0:
        _error(f"{path}.value.denominator", "must be nonzero")


def _validate_permutation(value: Any, path: str, *, degree: int | None = None) -> None:
    data = _exact_keys(value, {"degree", "images"}, f"{path}.value")
    _integer(data["degree"], f"{path}.value.degree")
    if data["degree"] < 0:
        _error(f"{path}.value.degree", "must be nonnegative")
    if degree is not None and data["degree"] != degree:
        _error(f"{path}.value.degree", f"must be {degree}")
    images = data["images"]
    if not isinstance(images, list):
        _error(f"{path}.value.images", "must be a JSON list")
    if len(images) != data["degree"]:
        _error(f"{path}.value.images", "length must equal degree")
    if any(isinstance(item, bool) or not isinstance(item, int) for item in images):
        _error(f"{path}.value.images", "must contain only integers")
    if sorted(images) != list(range(1, data["degree"] + 1)):
        _error(f"{path}.value.images", "must be a bijection of 1..degree")


def _validate_polynomial(value: Any, path: str, *, variables: list[str] | None = None, x_degree: int | None = None) -> None:
    data = _exact_keys(value, {"coefficient_ring", "variable", "terms"}, f"{path}.value")
    _string(data["coefficient_ring"], f"{path}.value.coefficient_ring")
    _string(data["variable"], f"{path}.value.variable")
    if variables is not None and data["variable"] != variables[0]:
        _error(f"{path}.value.variable", f"must be {variables[0]!r}")
    terms = data["terms"]
    if not isinstance(terms, list):
        _error(f"{path}.value.terms", "must be a JSON list")
    exponents: list[int] = []
    for index, term in enumerate(terms):
        term_data = _exact_keys(term, {"exponent", "coefficient"}, f"{path}.value.terms[{index}]")
        _integer(term_data["exponent"], f"{path}.value.terms[{index}].exponent")
        if term_data["exponent"] < 0:
            _error(f"{path}.value.terms[{index}].exponent", "must be nonnegative")
        exponents.append(term_data["exponent"])
        _tagged(term_data["coefficient"], f"{path}.value.terms[{index}].coefficient")
    if len(exponents) != len(set(exponents)):
        _error(f"{path}.value.terms", "cannot contain duplicate exponents")
    if x_degree is not None and (not exponents or max(exponents) != x_degree):
        _error(f"{path}.value.terms", f"must have degree {x_degree}")


def _validate_multivariate_polynomial(
    value: Any,
    path: str,
    *,
    variables: list[str] | None = None,
    coefficient_ring: str | None = None,
    x_degree: int | None = None,
) -> None:
    data = _exact_keys(value, {"coefficient_ring", "variables", "terms"}, f"{path}.value")
    _string(data["coefficient_ring"], f"{path}.value.coefficient_ring")
    if coefficient_ring is not None and data["coefficient_ring"] != coefficient_ring:
        _error(f"{path}.value.coefficient_ring", f"must be {coefficient_ring!r}")
    raw_variables = data["variables"]
    if not isinstance(raw_variables, list) or not raw_variables or any(not isinstance(item, str) or not item for item in raw_variables):
        _error(f"{path}.value.variables", "must be a non-empty list of strings")
    if len(raw_variables) != len(set(raw_variables)):
        _error(f"{path}.value.variables", "must contain unique names")
    if variables is not None and raw_variables != variables:
        _error(f"{path}.value.variables", f"must be exactly {variables!r}")
    terms = data["terms"]
    if not isinstance(terms, list):
        _error(f"{path}.value.terms", "must be a JSON list")
    monomials: list[tuple[int, ...]] = []
    for index, term in enumerate(terms):
        term_data = _exact_keys(term, {"exponents", "coefficient"}, f"{path}.value.terms[{index}]")
        exponents = term_data["exponents"]
        if not isinstance(exponents, list) or len(exponents) != len(raw_variables):
            _error(f"{path}.value.terms[{index}].exponents", "must have one entry per declared variable")
        for exponent_index, exponent in enumerate(exponents):
            _integer(exponent, f"{path}.value.terms[{index}].exponents[{exponent_index}]")
            if exponent < 0:
                _error(f"{path}.value.terms[{index}].exponents[{exponent_index}]", "must be nonnegative")
        monomial = tuple(exponents)
        if monomial in monomials:
            _error(f"{path}.value.terms[{index}].exponents", "duplicates an earlier monomial")
        monomials.append(monomial)
        _tagged(term_data["coefficient"], f"{path}.value.terms[{index}].coefficient")
    if x_degree is not None and (not monomials or max(item[-1] for item in monomials) != x_degree):
        _error(f"{path}.value.terms", f"must have X-degree {x_degree}")


def _validate_field(value: Any, path: str, *, presentation: bool | None = None) -> None:
    expected = {"defining_polynomial", "generator"}
    data = _exact_keys(value, expected, f"{path}.value")
    _string(data["generator"], f"{path}.value.generator")
    poly_tag = _tag(data["defining_polynomial"], f"{path}.value.defining_polynomial", "polynomial")
    _validate_polynomial(poly_tag["value"], f"{path}.value.defining_polynomial")
    if poly_tag["value"]["coefficient_ring"] != "Q":
        _error(f"{path}.value.defining_polynomial", "must be over Q")


def _validate_field_element(value: Any, path: str, *, field_type: str) -> None:
    data = _exact_keys(value, {"field", "coefficients"}, f"{path}.value")
    _tagged(data["field"], f"{path}.value.field", field_type)
    coefficients = data["coefficients"]
    if not isinstance(coefficients, list):
        _error(f"{path}.value.coefficients", "must be a JSON list")
    for index, coefficient in enumerate(coefficients):
        _tagged(coefficient, f"{path}.value.coefficients[{index}]", ("integer", "rational"))


def _validate_function_field(value: Any, path: str) -> None:
    data = _exact_keys(
        value, {"constant_field", "transcendental", "generators", "relations", "degree"}, f"{path}.value"
    )
    constant = data["constant_field"]
    if isinstance(constant, str):
        if constant != "Q":
            _error(f"{path}.value.constant_field", "string descriptor must be 'Q'")
    else:
        _tagged(constant, f"{path}.value.constant_field", ("number_field", "field_presentation"))
    _string(data["transcendental"], f"{path}.value.transcendental")
    generators = data["generators"]
    if not isinstance(generators, list) or any(not isinstance(item, str) or not item for item in generators):
        _error(f"{path}.value.generators", "must be a list of non-empty strings")
    if len(generators) != len(set(generators)) or data["transcendental"] in generators:
        _error(f"{path}.value.generators", "names must be unique and exclude the transcendental")
    relations = data["relations"]
    if not isinstance(relations, list):
        _error(f"{path}.value.relations", "must be a JSON list")
    expected_variables = [data["transcendental"], *generators]
    for index, relation in enumerate(relations):
        tag = _tag(relation, f"{path}.value.relations[{index}]", "multivariate_polynomial")
        _validate_multivariate_polynomial(tag["value"], f"{path}.value.relations[{index}]")
        if tag["value"]["variables"] != expected_variables:
            _error(f"{path}.value.relations[{index}].value.variables", f"must be {expected_variables!r}")
    degree = data["degree"]
    if degree is not None:
        _integer(degree, f"{path}.value.degree", positive=True)


def _validate_rational_function(value: Any, path: str, *, multivariate: bool) -> None:
    data = _exact_keys(value, {"numerator", "denominator"}, f"{path}.value")
    expected = "multivariate_polynomial" if multivariate else "polynomial"
    for name in ("numerator", "denominator"):
        tag = _tag(data[name], f"{path}.value.{name}", expected)
        if multivariate:
            _validate_multivariate_polynomial(tag["value"], f"{path}.value.{name}")
        else:
            _validate_polynomial(tag["value"], f"{path}.value.{name}")


def _validate_rational_map(value: Any, path: str) -> None:
    data = _exact_keys(value, {"source_variables", "target_coordinates", "coordinate_functions"}, f"{path}.value")
    for name in ("source_variables", "target_coordinates"):
        entries = data[name]
        if not isinstance(entries, list) or not entries or any(not isinstance(item, str) or not item for item in entries):
            _error(f"{path}.value.{name}", "must be a non-empty list of strings")
        if len(entries) != len(set(entries)):
            _error(f"{path}.value.{name}", "must contain unique names")
    functions = data["coordinate_functions"]
    if not isinstance(functions, list) or len(functions) != len(data["target_coordinates"]):
        _error(f"{path}.value.coordinate_functions", "must contain one function per target coordinate")
    for index, function in enumerate(functions):
        _tagged(function, f"{path}.value.coordinate_functions[{index}]", ("polynomial", "multivariate_polynomial", "rational_function", "multivariate_rational_function"))


def _validate_field_automorphism(value: Any, path: str) -> None:
    data = _exact_keys(value, {"field", "generator_image"}, f"{path}.value")
    field_tag = _tag(data["field"], f"{path}.value.field", ("number_field", "field_presentation"))
    element_type = "algebraic_number" if field_tag["type"] == "number_field" else "field_element"
    image_tag = _tag(data["generator_image"], f"{path}.value.generator_image", element_type)
    _validate_field_element(image_tag["value"], f"{path}.value.generator_image", field_type=field_tag["type"])


def _validate_tagged_value(typ: str, value: Any, path: str) -> None:
    if typ == "integer":
        _validate_integer(value, path)
    elif typ == "rational":
        _validate_rational(value, path)
    elif typ == "permutation":
        _validate_permutation(value, path)
    elif typ == "polynomial":
        _validate_polynomial(value, path)
    elif typ == "multivariate_polynomial":
        _validate_multivariate_polynomial(value, path)
    elif typ == "tuple" or typ == "sequence":
        if not isinstance(value, list):
            _error(f"{path}.value", "must be a JSON list")
        for index, item in enumerate(value):
            _tagged(item, f"{path}.value[{index}]")
    elif typ in {"number_field", "field_presentation"}:
        _validate_field(value, path)
    elif typ == "algebraic_number":
        _validate_field_element(value, path, field_type="number_field")
    elif typ == "field_element":
        _validate_field_element(value, path, field_type="field_presentation")
    elif typ == "function_field":
        _validate_function_field(value, path)
    elif typ == "rational_function":
        _validate_rational_function(value, path, multivariate=False)
    elif typ == "multivariate_rational_function":
        _validate_rational_function(value, path, multivariate=True)
    elif typ == "rational_map":
        _validate_rational_map(value, path)
    elif typ == "field_automorphism":
        _validate_field_automorphism(value, path)
    elif typ == "structured_json":
        _validate_structured_value(value, path)
    elif typ == "permutation_group":
        data = _exact_keys(value, {"degree", "generators"}, f"{path}.value")
        _integer(data["degree"], f"{path}.value.degree")
        if not isinstance(data["generators"], list):
            _error(f"{path}.value.generators", "must be a JSON list")
        for index, generator in enumerate(data["generators"]):
            tag = _tag(generator, f"{path}.value.generators[{index}]", "permutation")
            _validate_permutation(tag["value"], f"{path}.value.generators[{index}]", degree=data["degree"])
    else:
        # The M23 checkpoint routes do not use these generic object types, but
        # a format validator still traverses them so aliases cannot hide in a
        # nested value.
        _error(path, f"object type {typ!r} is not supported by an M23 checkpoint")


def _validate_structured_value(value: Any, path: str) -> None:
    if isinstance(value, Mapping):
        if set(value) == {"type", "value"}:
            _tagged(value, path)
            return
        if any(not isinstance(key, str) for key in value):
            _error(path, "metadata keys must be strings")
        for key, child in value.items():
            _validate_structured_value(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _validate_structured_value(child, f"{path}[{index}]")
    elif value is None or isinstance(value, (bool, int, float, str)):
        return
    else:
        _error(path, "contains a value that is not JSON-compatible")


def _structured(value: Any, keys: set[str], path: str = "submission") -> Mapping[str, Any]:
    tag = _tag(value, path, "structured_json")
    data = _exact_keys(tag["value"], keys, f"{path}.value")
    return data


def _permutation_tuple(value: Any, path: str, *, length: int = 3) -> None:
    if not isinstance(value, Mapping):
        _error(
            path,
            "must be a tagged tuple of permutation objects, not a raw JSON list",
            expected='{"type":"tuple","value":[<permutation objects>]}',
        )
    if value.get("type") == "permutation_tuple":
        _error(path, "type `permutation_tuple` does not exist; use type `tuple`")
    tag = _tag(value, path, "tuple")
    entries = tag["value"]
    if not isinstance(entries, list) or len(entries) != length:
        _error(f"{path}.value", f"must contain exactly {length} entries", expected="a tagged tuple")
    for index, entry in enumerate(entries):
        permutation = _tag(entry, f"{path}.value[{index}]", "permutation")
        _validate_permutation(permutation["value"], f"{path}.value[{index}]", degree=23)


def _open_branch_tuple(value: Any, path: str) -> None:
    labels = None
    if isinstance(value, Mapping) and value.get("type") == "structured_json":
        tag = _tag(value, path, "structured_json")
        data = _mapping(tag["value"], f"{path}.value")
        if not {"permutations"} <= set(data) <= {"permutations", "class_labels"}:
            _error(f"{path}.value", "must contain permutations and optional class_labels")
        labels = data.get("class_labels")
        value = data["permutations"]
        if labels is not None and (not isinstance(labels, list) or not all(isinstance(label, str) and label.strip() for label in labels)):
            _error(f"{path}.value.class_labels", "must be a list of plain string metadata")
    tag = _tag(value, path, "tuple")
    entries = tag["value"]
    if not isinstance(entries, list) or len(entries) < 3:
        _error(f"{path}.value", "must contain at least three permutations")
    if labels is not None and len(labels) != len(entries):
        _error(f"{path}.value.class_labels", "must match the number of permutations")
    for index, entry in enumerate(entries):
        permutation = _tag(entry, f"{path}.value[{index}]", "permutation")
        _validate_permutation(permutation["value"], f"{path}.value[{index}]", degree=23)


def _m23_tuple(value: Any, path: str) -> None:
    data = _structured(value, {"permutations", "class_labels"}, path)
    _permutation_tuple(data["permutations"], f"{path}.value.permutations")
    labels = data["class_labels"]
    if not isinstance(labels, list) or len(labels) != 3 or any(not isinstance(label, str) for label in labels):
        _error(f"{path}.value.class_labels", "must be a three-entry list of plain string metadata")


def validate_m23_generating_tuple_format(obj: Any) -> None:
    """Validate the documented M23-1 submission tree."""

    _m23_tuple(obj, "m23-1")


def validate_m23_nielsen_seven_format(obj: Any) -> None:
    """Validate seven complete M23-1 submission objects."""

    data = _structured(obj, {"representatives"}, "m23-2")
    representatives = data["representatives"]
    if not isinstance(representatives, list) or len(representatives) != 7:
        _error("m23-2.value.representatives", "must contain exactly seven complete M23-1 submission objects")
    for index, representative in enumerate(representatives):
        _m23_tuple(representative, f"m23-2.value.representatives[{index}]")


def _q_family(value: Any, path: str, *, wrapper: bool = False) -> None:
    if wrapper:
        data = _structured(value, {"family"}, path)
        value = data["family"]
        path = f"{path}.value.family"
    tag = _tag(value, path, ("multivariate_polynomial", "function_field"))
    if tag["type"] == "multivariate_polynomial":
        _validate_multivariate_polynomial(tag["value"], path, variables=["T", "X"], coefficient_ring="Q", x_degree=23)
    else:
        _validate_function_field(tag["value"], path)
        data = tag["value"]
        if data["constant_field"] != "Q" or data["transcendental"] != "T" or data["generators"] != ["X"]:
            _error(path, "must present a Q(T) cover with generator X")
        if len(data["relations"]) != 1 or data["degree"] != 23:
            _error(path, "must have one degree-23 defining relation")
        relation = data["relations"][0]
        _validate_multivariate_polynomial(relation["value"], f"{path}.value.relations[0]", variables=["T", "X"], coefficient_ring="Q", x_degree=23)


def _cover_marking(data: Mapping[str, Any], path: str) -> None:
    _permutation_tuple(data["branch_cycles"], f"{path}.branch_cycles")
    marking = _tag(data["marking_conjugator"], f"{path}.marking_conjugator", "permutation")
    _validate_permutation(marking["value"], f"{path}.marking_conjugator", degree=23)
    word = data["monodromy_braid_word"]
    if not isinstance(word, list) or any(isinstance(item, bool) or not isinstance(item, int) or item == 0 or abs(item) > 2 for item in word):
        _error(f"{path}.monodromy_braid_word", "must be a list of signed B3 generators in {-2,-1,1,2}")


def _q_cover(value: Any, path: str, *, allow_reduction_prime: bool = False) -> None:
    if not isinstance(value, Mapping):
        _q_family(value, path)
        return
    tag = _tag(value, path)
    if tag["type"] in {"multivariate_polynomial", "function_field"}:
        _q_family(value, path)
        return
    if tag["type"] != "structured_json":
        _error(path, "must be a Q(T) family or a structured cover wrapper")
    keys = set(tag["value"])
    base = {"family"}
    branched = base | {"branch_cycles"}
    marked = base | {"branch_cycles", "marking_conjugator", "monodromy_braid_word"}
    allowed = (base, branched, marked)
    if allow_reduction_prime:
        allowed += (base | {"reduction_prime"}, marked | {"reduction_prime"})
    if not any(keys == candidate for candidate in allowed):
        _error(path, "has an unsupported cover-wrapper shape", expected=f"one of {sorted(map(sorted, allowed))}")
    data = tag["value"]
    _q_family(data["family"], f"{path}.value.family")
    if "reduction_prime" in data:
        _tagged(data["reduction_prime"], f"{path}.value.reduction_prime", "integer")
    if keys == branched:
        _open_branch_tuple(data["branch_cycles"], f"{path}.value.branch_cycles")
    if keys == marked or keys == marked | {"reduction_prime"}:
        _cover_marking(data, f"{path}.value")


def _number_field_cover(value: Any, path: str) -> None:
    tag = _tag(value, path, "structured_json")
    keys = set(tag["value"])
    base = {"coefficient_field", "cover"}
    with_sqrt = base | {"sqrt_minus_23"}
    marked = base | {"branch_cycles", "marking_conjugator", "monodromy_braid_word"}
    marked_sqrt = marked | {"sqrt_minus_23"}
    allowed = (base, with_sqrt, marked, marked_sqrt)
    if not any(keys == candidate for candidate in allowed):
        _error(path, "has an unsupported number-field cover shape", expected=f"one of {sorted(map(sorted, allowed))}")
    data = tag["value"]
    field = _tag(data["coefficient_field"], f"{path}.value.coefficient_field", ("number_field", "field_presentation"))
    _validate_field(field["value"], f"{path}.value.coefficient_field")
    cover = _tag(data["cover"], f"{path}.value.cover", ("multivariate_polynomial", "function_field"))
    if cover["type"] == "multivariate_polynomial":
        _validate_multivariate_polynomial(cover["value"], f"{path}.value.cover", variables=["T", "X"], coefficient_ring="K", x_degree=23)
    else:
        _validate_function_field(cover["value"], f"{path}.value.cover")
        if cover["value"]["constant_field"] != data["coefficient_field"] or cover["value"]["transcendental"] != "T" or cover["value"]["generators"] != ["X"] or cover["value"]["degree"] != 23 or len(cover["value"]["relations"]) != 1:
            _error(f"{path}.value.cover", "must be one degree-23 function-field relation over the declared field")
        _validate_multivariate_polynomial(
            cover["value"]["relations"][0]["value"],
            f"{path}.value.cover.value.relations[0]",
            variables=["T", "X"],
            coefficient_ring="K",
            x_degree=23,
        )
    if "sqrt_minus_23" in data:
        _tagged(data["sqrt_minus_23"], f"{path}.value.sqrt_minus_23", "algebraic_number" if field["type"] == "number_field" else "field_element")
    if keys == marked or keys == marked_sqrt:
        _cover_marking(data, f"{path}.value")


QUADRATIC_MARKED_KEYS = {
    "branch_cycles", "coefficient_field", "conjugate_branch_cycles", "conjugate_marking_conjugator",
    "conjugate_monodromy_braid_word", "cover", "cyclotomic_power", "inverse_isomorphism",
    "isomorphism", "isomorphism_sheet_map", "marking_conjugator", "monodromy_braid_word", "sigma",
}

GENERAL_MARKED_KEYS = {
    "automorphisms", "branch_cycles", "coefficient_field", "conjugate_isomorphisms", "cover",
    "marking_conjugator", "monodromy_braid_word", "sqrt_minus_23",
}

QUADRATIC_DESCENT_KEYS = QUADRATIC_MARKED_KEYS | {
    "conjugate_branch_cycles", "conjugate_marking_conjugator", "conjugate_monodromy_braid_word",
    "descended_family", "descended_marking_conjugator", "descended_monodromy_braid_word",
    "descent_inverse", "descent_isomorphism", "descent_sheet_map", "inverse_isomorphism",
    "isomorphism", "isomorphism_sheet_map", "sigma",
}

GENERAL_DESCENT_KEYS = GENERAL_MARKED_KEYS | {
    "descended_family", "descended_marking_conjugator", "descended_monodromy_braid_word",
    "descent_inverse", "descent_isomorphism", "descent_sheet_map",
}


def _quadratic_marked(value: Any, path: str) -> Mapping[str, Any]:
    data = _structured(value, QUADRATIC_MARKED_KEYS, path)
    field = _tag(data["coefficient_field"], f"{path}.value.coefficient_field", "number_field")
    _validate_field(field["value"], f"{path}.value.coefficient_field")
    _tagged(data["cover"], f"{path}.value.cover", ("multivariate_polynomial", "function_field"))
    cover = data["cover"]
    if cover["type"] == "multivariate_polynomial":
        _validate_multivariate_polynomial(cover["value"], f"{path}.value.cover", variables=["T", "X"], coefficient_ring="K", x_degree=23)
    else:
        _validate_function_field(cover["value"], f"{path}.value.cover")
        if cover["value"]["constant_field"] != data["coefficient_field"] or cover["value"]["transcendental"] != "T" or cover["value"]["generators"] != ["X"] or cover["value"]["degree"] != 23 or len(cover["value"]["relations"]) != 1:
            _error(f"{path}.value.cover", "must be one degree-23 function-field relation over the declared field")
        _validate_multivariate_polynomial(
            cover["value"]["relations"][0]["value"],
            f"{path}.value.cover.value.relations[0]",
            variables=["T", "X"],
            coefficient_ring="K",
            x_degree=23,
        )
    _permutation_tuple(data["branch_cycles"], f"{path}.value.branch_cycles")
    _permutation_tuple(data["conjugate_branch_cycles"], f"{path}.value.conjugate_branch_cycles")
    for name in ("marking_conjugator", "conjugate_marking_conjugator", "isomorphism_sheet_map"):
        tag = _tag(data[name], f"{path}.value.{name}", "permutation")
        _validate_permutation(tag["value"], f"{path}.value.{name}", degree=23)
    for name in ("isomorphism", "inverse_isomorphism"):
        _tagged(data[name], f"{path}.value.{name}", "multivariate_rational_function")
    for name in ("cyclotomic_power",):
        _tagged(data[name], f"{path}.value.{name}", "integer")
    _tagged(data["sigma"], f"{path}.value.sigma", "field_automorphism")
    for name in ("monodromy_braid_word", "conjugate_monodromy_braid_word"):
        if not isinstance(data[name], list) or any(isinstance(item, bool) or not isinstance(item, int) or item == 0 or abs(item) > 2 for item in data[name]):
            _error(f"{path}.value.{name}", "must be a list of signed B3 generators in {-2,-1,1,2}")
    return data


def _general_marked(value: Any, path: str) -> Mapping[str, Any]:
    data = _structured(value, GENERAL_MARKED_KEYS, path)
    field = _tag(data["coefficient_field"], f"{path}.value.coefficient_field", ("number_field", "field_presentation"))
    _validate_field(field["value"], f"{path}.value.coefficient_field")
    _tagged(data["sqrt_minus_23"], f"{path}.value.sqrt_minus_23", "algebraic_number" if field["type"] == "number_field" else "field_element")
    _permutation_tuple(data["branch_cycles"], f"{path}.value.branch_cycles")
    cover_path = f"{path}.value.cover"
    _tagged(data["cover"], cover_path, ("multivariate_polynomial", "function_field"))
    if data["cover"]["type"] == "multivariate_polynomial":
        _validate_multivariate_polynomial(data["cover"]["value"], cover_path, variables=["T", "X"], coefficient_ring="K", x_degree=23)
    else:
        _validate_function_field(data["cover"]["value"], cover_path)
        if data["cover"]["value"]["constant_field"] != data["coefficient_field"] or data["cover"]["value"]["transcendental"] != "T" or data["cover"]["value"]["generators"] != ["X"] or data["cover"]["value"]["degree"] != 23 or len(data["cover"]["value"]["relations"]) != 1:
            _error(cover_path, "must be one degree-23 function-field relation over the declared field")
        _validate_multivariate_polynomial(
            data["cover"]["value"]["relations"][0]["value"],
            f"{cover_path}.value.relations[0]",
            variables=["T", "X"],
            coefficient_ring="K",
            x_degree=23,
        )
    for name in ("marking_conjugator",):
        tag = _tag(data[name], f"{path}.value.{name}", "permutation")
        _validate_permutation(tag["value"], f"{path}.value.{name}", degree=23)
    if not isinstance(data["automorphisms"], list) or not data["automorphisms"]:
        _error(f"{path}.value.automorphisms", "must be a non-empty list")
    for index, automorphism in enumerate(data["automorphisms"]):
        _tagged(automorphism, f"{path}.value.automorphisms[{index}]", "field_automorphism")
    records = data["conjugate_isomorphisms"]
    if not isinstance(records, list) or not records:
        _error(f"{path}.value.conjugate_isomorphisms", "must be a non-empty list")
    for index, record in enumerate(records):
        record_data = _exact_keys(record, {
            "automorphism", "conjugate_branch_cycles", "conjugate_marking_conjugator",
            "conjugate_monodromy_braid_word", "cyclotomic_power", "inverse_isomorphism",
            "isomorphism", "sheet_map",
        }, f"{path}.value.conjugate_isomorphisms[{index}]")
        _tagged(record_data["automorphism"], f"{path}.value.conjugate_isomorphisms[{index}].automorphism", "field_automorphism")
        _permutation_tuple(record_data["conjugate_branch_cycles"], f"{path}.value.conjugate_isomorphisms[{index}].conjugate_branch_cycles")
        for name in ("conjugate_marking_conjugator", "sheet_map"):
            tag = _tag(record_data[name], f"{path}.value.conjugate_isomorphisms[{index}].{name}", "permutation")
            _validate_permutation(tag["value"], f"{path}.value.conjugate_isomorphisms[{index}].{name}", degree=23)
        for name in ("isomorphism", "inverse_isomorphism"):
            _tagged(record_data[name], f"{path}.value.conjugate_isomorphisms[{index}].{name}", "multivariate_rational_function")
        _tagged(record_data["cyclotomic_power"], f"{path}.value.conjugate_isomorphisms[{index}].cyclotomic_power", "integer")
        word = record_data["conjugate_monodromy_braid_word"]
        if not isinstance(word, list) or any(isinstance(item, bool) or not isinstance(item, int) or item == 0 or abs(item) > 2 for item in word):
            _error(f"{path}.value.conjugate_isomorphisms[{index}].conjugate_monodromy_braid_word", "must be a list of signed B3 generators")
    word = data["monodromy_braid_word"]
    if not isinstance(word, list) or any(isinstance(item, bool) or not isinstance(item, int) or item == 0 or abs(item) > 2 for item in word):
        _error(f"{path}.value.monodromy_braid_word", "must be a list of signed B3 generators")
    return data


def validate_m23_geometric_cover_format(obj: Any) -> None:
    """Validate either the Q-family or number-field M23-3 tree."""

    if isinstance(obj, Mapping) and set(obj) == {"type", "value"} and obj.get("type") in {"multivariate_polynomial", "function_field"}:
        _q_family(obj, "m23-3")
        return
    if isinstance(obj, Mapping) and set(obj) == {"type", "value"} and obj.get("type") == "structured_json":
        value = obj["value"]
        if isinstance(value, Mapping) and {"coefficient_field", "cover"}.issubset(value):
            _number_field_cover(obj, "m23-3")
            return
        _q_cover(obj, "m23-3")
        return
    _error("m23-3", "must be a tagged Q-family or structured cover package")


def validate_m23_field_of_moduli_format(obj: Any) -> None:
    """Validate the documented M23-4 direct, quadratic, or general route."""

    if isinstance(obj, Mapping) and obj.get("type") == "structured_json" and isinstance(obj.get("value"), Mapping):
        keys = set(obj["value"])
        if keys == QUADRATIC_MARKED_KEYS:
            _quadratic_marked(obj, "m23-4")
            return
        if keys == GENERAL_MARKED_KEYS:
            _general_marked(obj, "m23-4")
            return
    _q_cover(obj, "m23-4")


def _validate_descent_common(data: Mapping[str, Any], path: str) -> None:
    _quadratic_marked({"type": "structured_json", "value": {key: data[key] for key in QUADRATIC_MARKED_KEYS}}, path)
    _q_family(data["descended_family"], f"{path}.value.descended_family")
    _tagged(data["descent_isomorphism"], f"{path}.value.descent_isomorphism", "multivariate_rational_function")
    _tagged(data["descent_inverse"], f"{path}.value.descent_inverse", "multivariate_rational_function")
    for name in ("descent_sheet_map", "descended_marking_conjugator"):
        tag = _tag(data[name], f"{path}.value.{name}", "permutation")
        _validate_permutation(tag["value"], f"{path}.value.{name}", degree=23)
    if not isinstance(data["descended_monodromy_braid_word"], list) or any(isinstance(item, bool) or not isinstance(item, int) or item == 0 or abs(item) > 2 for item in data["descended_monodromy_braid_word"]):
        _error(f"{path}.value.descended_monodromy_braid_word", "must be a list of signed B3 generators")


def validate_m23_descended_cover_format(obj: Any) -> None:
    """Validate the documented M23-5 quadratic or general descent tree."""

    tag = _tag(obj, "m23-5", "structured_json")
    keys = set(tag["value"])
    if keys == QUADRATIC_DESCENT_KEYS:
        _validate_descent_common(tag["value"], "m23-5")
        return
    if keys == GENERAL_DESCENT_KEYS:
        _general_marked({"type": "structured_json", "value": {key: tag["value"][key] for key in GENERAL_MARKED_KEYS}}, "m23-5")
        _q_family(tag["value"]["descended_family"], "m23-5.value.descended_family")
        _tagged(tag["value"]["descent_isomorphism"], "m23-5.value.descent_isomorphism", "multivariate_rational_function")
        _tagged(tag["value"]["descent_inverse"], "m23-5.value.descent_inverse", "multivariate_rational_function")
        for name in ("descent_sheet_map", "descended_marking_conjugator"):
            permutation = _tag(tag["value"][name], f"m23-5.value.{name}", "permutation")
            _validate_permutation(permutation["value"], f"m23-5.value.{name}", degree=23)
        if not isinstance(tag["value"]["descended_monodromy_braid_word"], list):
            _error("m23-5.value.descended_monodromy_braid_word", "must be a list")
        return
    _q_cover(obj, "m23-5")


def validate_m23_regular_qt_format(obj: Any) -> None:
    """Validate the M23-6 regular-family wrapper."""

    _q_cover(obj, "m23-6", allow_reduction_prime=True)


def validate_m23_terminal_format(obj: Any) -> None:
    """Validate either the direct polynomial or specialization bundle route."""

    if isinstance(obj, Mapping) and obj.get("type") == "polynomial":
        tag = _tag(obj, "m23-7", "polynomial")
        _validate_polynomial(tag["value"], "m23-7", variables=["X"], x_degree=23)
        if tag["value"]["coefficient_ring"] != "Q":
            _error("m23-7.value.coefficient_ring", "must be 'Q'")
        return
    data = _structured(obj, {"family", "parameter", "polynomial", "frobenius_prime"}, "m23-7")
    _q_cover(data["family"], "m23-7.value.family", allow_reduction_prime=True)
    _tagged(data["parameter"], "m23-7.value.parameter", ("integer", "rational"))
    polynomial = _tag(data["polynomial"], "m23-7.value.polynomial", "polynomial")
    _validate_polynomial(polynomial["value"], "m23-7.value.polynomial", variables=["X"], x_degree=23)
    if polynomial["value"]["coefficient_ring"] != "Q":
        _error("m23-7.value.polynomial.value.coefficient_ring", "must be 'Q'")
    _tagged(data["frobenius_prime"], "m23-7.value.frobenius_prime", "integer")


__all__ = [
    "M23FormatError",
    "validate_m23_generating_tuple_format",
    "validate_m23_nielsen_seven_format",
    "validate_m23_geometric_cover_format",
    "validate_m23_field_of_moduli_format",
    "validate_m23_descended_cover_format",
    "validate_m23_regular_qt_format",
    "validate_m23_terminal_format",
]
