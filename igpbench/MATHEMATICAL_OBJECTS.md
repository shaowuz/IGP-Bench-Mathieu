# Mathematical Object Serialization Reference

This document is the public, canonical API reference for exact mathematical
objects in IGPBench. It is benchmark documentation, not literature: do not
search the literature corpus for these encodings. The same text is available
through the public `read_instructions({})` operation under the
`mathematical_objects_reference` field. The separate
`MATHEMATICAL_OBJECTS_INDEX.json` resource powers exact lookup through
`mathematical_object_search({"name":"<object type>"})`; task briefs name the
lookup strings that apply to each checkpoint.

## Contents

- [Common rules](#common-rules)
- [Scalar objects](#scalar-objects): `integer`, `rational`
- [Ordered and tagged containers](#ordered-and-tagged-containers): `tuple`, `structured_json`
- [Finite permutation objects](#finite-permutation-objects): `permutation`
- [Polynomial objects](#polynomial-objects): `polynomial`, `multivariate_polynomial`
- [Exact fields and elements](#exact-fields-and-elements): `number_field`, `algebraic_number`, `field_presentation`, `field_element`
- [Function fields](#function-fields): `function_field`
- [Maps and isomorphisms](#maps-and-isomorphisms): `rational_function`, `multivariate_rational_function`, `rational_map`, `field_automorphism`
- [Other generic objects](#other-generic-objects): `sequence`, `finite_set`, `partition`, `matrix`, `table`, `algebraic_point`, `algebraic_curve`, `divisor`, `opaque_file`
- [M23 composition](#m23-composition)

## Common rules

Every mathematical object is a JSON object with exactly two keys:

```json
{"type": "<object type>", "value": <type-specific value>}
```

The `type` is one of the names defined in this document. Type names are exact;
there are no aliases. In particular, `permutation_tuple` is not a type. A
tuple of permutations is a `tuple` whose elements are `permutation` objects.

Nested mathematical values must be complete tagged objects. Plain JSON strings,
numbers, booleans, nulls, arrays, and objects without the two-key tag are
allowed only where the surrounding type explicitly says they are metadata.
Integers and rational numbers used as mathematical coefficients are tagged,
not bare JSON numbers.

Lists of terms are written in increasing exponent order after zero terms are
removed. The parser canonicalizes rational fractions to lowest terms with a
positive denominator. These canonicalization rules do not change the
mathematical object; they make its serialized form deterministic.

## Scalar objects

### `integer`

`value` is one JSON integer. It represents an element of `Z`.

```json
{"type": "integer", "value": -7}
```

### `rational`

`value` has exactly `numerator` and `denominator`, both JSON integers, with a
nonzero denominator. The represented number is numerator / denominator.

```json
{
  "type": "rational",
  "value": {"numerator": -3, "denominator": 5}
}
```

The canonical form has a positive denominator and coprime numerator and
denominator. An integer coefficient may use `integer` instead of an equivalent
`rational` with denominator 1.

## Ordered and tagged containers

### `tuple`

`value` is a JSON list of complete tagged mathematical objects. It is ordered;
the position of every element is mathematically significant. The empty tuple
is allowed by the generic object language, while task checkpoints may require
a particular length.

```json
{
  "type": "tuple",
  "value": [
    {"type": "integer", "value": 2},
    {"type": "rational", "value": {"numerator": 1, "denominator": 3}}
  ]
}
```

### `structured_json`

`value` is JSON data used to compose a task-specific certificate. Object keys
are metadata keys chosen by that checkpoint; their names and required/optional
status are defined by the task contract. Any nested mathematical value is
still a complete tagged object, and arrays preserve order. Plain JSON fields
are metadata only when the checkpoint explicitly declares them as such.

For example, `class_labels` is metadata in this toy degree-3 wrapper, while
`permutations` contains the mathematical object:

```json
{
  "type": "structured_json",
  "value": {
    "class_labels": ["transposition", "transposition"],
    "permutations": {
      "type": "tuple",
      "value": [
        {"type": "permutation", "value": {"degree": 3, "images": [2, 1, 3]}},
        {"type": "permutation", "value": {"degree": 3, "images": [1, 3, 2]}}
      ]
    }
  }
}
```

The wrapper above is only a serialization example; each checkpoint defines
its own tuple length, degree and admissible metadata.

## Finite permutation objects

### `permutation`

`value` has exactly `degree` and `images`. `degree` is a nonnegative JSON
integer. `images` is a list of exactly `degree` integers and must be a
permutation of `1, 2, ..., degree`; position `i` contains the image of `i`.

```json
{
  "type": "permutation",
  "value": {"degree": 3, "images": [2, 3, 1]}
}
```

### `permutation_group`

The value has exactly `degree` and `generators`, where `generators` is a list
of same-degree `permutation` objects. A task that needs a group object must
state that explicitly; a list of generators is not an implicit group.

```json
{
  "type": "permutation_group",
  "value": {
    "degree": 3,
    "generators": [
      {"type": "permutation", "value": {"degree": 3, "images": [2, 1, 3]}},
      {"type": "permutation", "value": {"degree": 3, "images": [2, 3, 1]}}
    ]
  }
}
```

## Polynomial objects

### `polynomial`

`value` has exactly `coefficient_ring`, `variable`, and `terms`.
`coefficient_ring` and `variable` are nonempty strings. `terms` is a list of
objects with exactly `exponent` and `coefficient`; exponents are nonnegative
integers and coefficients are tagged exact scalar or field objects permitted
by the declared ring.

For a polynomial over `Q`, use tagged `integer` or `rational` coefficients.
The following represents X² - 2:

```json
{
  "type": "polynomial",
  "value": {
    "coefficient_ring": "Q",
    "variable": "X",
    "terms": [
      {"exponent": 0, "coefficient": {"type": "integer", "value": -2}},
      {"exponent": 2, "coefficient": {"type": "integer", "value": 1}}
    ]
  }
}
```

### `multivariate_polynomial`

`value` has exactly `coefficient_ring`, `variables`, and `terms`.
`variables` is a nonempty list of distinct strings. Each term has exactly
`exponents` and `coefficient`; `exponents` is a list with one nonnegative
integer per variable, in the declared variable order.

The following represents X² - T in the ordered variables [T, X]:

```json
{
  "type": "multivariate_polynomial",
  "value": {
    "coefficient_ring": "Q",
    "variables": ["T", "X"],
    "terms": [
      {"exponents": [0, 2], "coefficient": {"type": "integer", "value": 1}},
      {"exponents": [1, 0], "coefficient": {"type": "integer", "value": -1}}
    ]
  }
}
```

For a polynomial in a number field, the coefficient-ring descriptor is task
defined (M23 uses `K`) and each non-rational coefficient is an exact element of
the separately submitted field. A coefficient is never a decimal approximation.

## Exact fields and elements

### `number_field`

`value` has exactly `defining_polynomial` and `generator`. The defining
polynomial is a tagged univariate `polynomial` over `Q`; `generator` is a
nonempty string naming its power-basis generator. The intended field is
Q[a]/(p(a)), where `a` is the named generator and p is the defining
polynomial. The generic object validator requires p to be monic and irreducible
over Q.

```json
{
  "type": "number_field",
  "value": {
    "defining_polynomial": {
      "type": "polynomial",
      "value": {
        "coefficient_ring": "Q",
        "variable": "Y",
        "terms": [
          {"exponent": 0, "coefficient": {"type": "integer", "value": 23}},
          {"exponent": 2, "coefficient": {"type": "integer", "value": 1}}
        ]
      }
    },
    "generator": "a"
  }
}
```

This example is Q(a) with a² + 23 = 0.

### `algebraic_number`

`value` has exactly `field` and `coefficients`. `field` is a tagged
`number_field`. `coefficients` is a list of tagged `integer` or `rational`
objects in the power basis [1, a, a², ...]. It may be shorter than the field
degree; missing trailing coordinates mean zero. The generic parser pads it to
the field degree.

```json
{
  "type": "algebraic_number",
  "value": {
    "field": {
      "type": "number_field",
      "value": {
        "defining_polynomial": {
          "type": "polynomial",
          "value": {
            "coefficient_ring": "Q",
            "variable": "Y",
            "terms": [
              {"exponent": 0, "coefficient": {"type": "integer", "value": 23}},
              {"exponent": 2, "coefficient": {"type": "integer", "value": 1}}
            ]
          }
        },
        "generator": "a"
      }
    },
    "coefficients": [
      {"type": "integer", "value": 0},
      {"type": "integer", "value": 1}
    ]
  }
}
```

The example is the element a = sqrt(-23). A field element is not portable
between presentations: its `field` value must be the exact same presentation
as the field that contains it.

### `field_presentation` and `field_element`

These have the same shapes as `number_field` and `algebraic_number`, with
`field_presentation` in place of `number_field` and `field_element` in place of
`algebraic_number`. They are for exact high-degree presentations whose field
property is proved by a task-owned verifier rather than by the generic parser.

```json
{
  "type": "field_presentation",
  "value": {
    "defining_polynomial": {
      "type": "polynomial",
      "value": {
        "coefficient_ring": "Q",
        "variable": "Y",
        "terms": [
          {"exponent": 0, "coefficient": {"type": "integer", "value": -2}},
          {"exponent": 3, "coefficient": {"type": "integer", "value": 1}}
        ]
      }
    },
    "generator": "a"
  }
}
```

## Function fields

### `function_field`

`value` has exactly `constant_field`, `transcendental`, `generators`,
`relations`, and `degree`.

- `constant_field` is the plain metadata string `"Q"` or a tagged
  `number_field`/`field_presentation`.
- `transcendental` is the nonempty name of the base parameter.
- `generators` is a list of distinct nonempty names, excluding the
  transcendental name.
- `relations` is a list of tagged `multivariate_polynomial` objects in the
  variable order `[transcendental, *generators]`.
- `degree` is a positive integer or null. For a finite presented cover, the
  task normally requires one relation and an explicit degree.

```json
{
  "type": "function_field",
  "value": {
    "constant_field": "Q",
    "transcendental": "T",
    "generators": ["X"],
    "relations": [
      {
        "type": "multivariate_polynomial",
        "value": {
          "coefficient_ring": "Q",
          "variables": ["T", "X"],
          "terms": [
            {"exponents": [0, 2], "coefficient": {"type": "integer", "value": 1}},
            {"exponents": [1, 0], "coefficient": {"type": "integer", "value": -1}}
          ]
        }
      }
    ],
    "degree": 2
  }
}
```

This is Q(T)(X) with X² - T = 0. The relation is the exact equation; a
function-field tag does not by itself prove smoothness, irreducibility,
ramification, or a Galois group.

## Maps and isomorphisms

### `rational_function` and `multivariate_rational_function`

The value of either type has exactly `numerator` and `denominator`, both
polynomial objects of the corresponding arity, with the same ring and
variables. The denominator must be nonzero. For a bivariate map used by M23,
use `multivariate_rational_function` with [T, X] polynomials:

```json
{
  "type": "multivariate_rational_function",
  "value": {
    "numerator": {
      "type": "multivariate_polynomial",
      "value": {
        "coefficient_ring": "K",
        "variables": ["T", "X"],
        "terms": [{"exponents": [0, 1], "coefficient": {"type": "integer", "value": 1}}]
      }
    },
    "denominator": {
      "type": "multivariate_polynomial",
      "value": {
        "coefficient_ring": "K",
        "variables": ["T", "X"],
        "terms": [{"exponents": [0, 0], "coefficient": {"type": "integer", "value": 1}}]
      }
    }
  }
}
```

In an M23 certificate, `numerator/denominator` describe the rational function
on the cover generator X. The task contract gives the source and target cover,
so the same serialization can represent a cover isomorphism and its inverse.

### `rational_map`

`value` has exactly `source_variables`, `target_coordinates`, and
`coordinate_functions`. The first two are lists of distinct nonempty strings;
there is one tagged polynomial or rational-function object in
`coordinate_functions` for each target coordinate. This is the general map
object; M23 equation-level isomorphisms use the bivariate rational-function
shape above.

```json
{
  "type": "rational_map",
  "value": {
    "source_variables": ["T", "X"],
    "target_coordinates": ["X"],
    "coordinate_functions": [
      {
        "type": "multivariate_polynomial",
        "value": {
          "coefficient_ring": "K",
          "variables": ["T", "X"],
          "terms": [{"exponents": [0, 1], "coefficient": {"type": "integer", "value": 1}}]
        }
      }
    ]
  }
}
```

### `field_automorphism`

`value` has exactly `field` and `generator_image`. `field` is a tagged
`number_field` or `field_presentation`; `generator_image` is respectively an
`algebraic_number` or `field_element` in that exact field presentation.

```json
{
  "type": "field_automorphism",
  "value": {
    "field": {
      "type": "number_field",
      "value": {
        "defining_polynomial": {
          "type": "polynomial",
          "value": {
            "coefficient_ring": "Q",
            "variable": "Y",
            "terms": [
              {"exponent": 0, "coefficient": {"type": "integer", "value": 23}},
              {"exponent": 2, "coefficient": {"type": "integer", "value": 1}}
            ]
          }
        },
        "generator": "a"
      }
    },
    "generator_image": {
      "type": "algebraic_number",
      "value": {
        "field": {
          "type": "number_field",
          "value": {
            "defining_polynomial": {
              "type": "polynomial",
              "value": {
                "coefficient_ring": "Q",
                "variable": "Y",
                "terms": [
                  {"exponent": 0, "coefficient": {"type": "integer", "value": 23}},
                  {"exponent": 2, "coefficient": {"type": "integer", "value": 1}}
                ]
              }
            },
            "generator": "a"
          }
        },
        "coefficients": [
          {"type": "integer", "value": 0},
          {"type": "integer", "value": -1}
        ]
      }
    }
  }
}
```

The example describes the conjugation a -> -a, but a field automorphism tag
only serializes the candidate map. A task verifier must still check that the
image satisfies the defining polynomial and that the submitted automorphisms
have the required group action.

## Other generic objects

These types are part of the same generic language. A task must still state
when one of them is accepted; they are never inferred from an untagged JSON
value.

### `sequence`, `finite_set`, and `partition`

`sequence` has a list of tagged objects and preserves order, just like
`tuple`; use `tuple` when the task names a mathematical tuple. `finite_set`
has a list of tagged objects, but the generic canonicalizer sorts it and
rejects duplicate members. `partition` has a list of nonempty blocks, each a
list of tagged objects; members are unique, blocks are disjoint, and the
canonicalizer sorts both members and blocks.

```json
{
  "type": "partition",
  "value": [
    [{"type": "integer", "value": 1}],
    [
      {"type": "integer", "value": 2},
      {"type": "integer", "value": 3}
    ]
  ]
}
```

### `matrix` and `table`

`matrix.value` has exactly `rows`, `cols`, and `entries`. The dimensions are
nonnegative integers; `entries` is a rectangular list of complete tagged
objects. `table.value` has exactly `columns` and `rows`; columns are unique
strings, and each row is a list of tagged objects whose width equals the
number of columns.

```json
{
  "type": "matrix",
  "value": {
    "rows": 2,
    "cols": 2,
    "entries": [
      [
        {"type": "integer", "value": 1},
        {"type": "integer", "value": 0}
      ],
      [
        {"type": "integer", "value": 0},
        {"type": "integer", "value": 1}
      ]
    ]
  }
}
```

### `algebraic_point` and `algebraic_curve`

An `algebraic_point` has exactly `coordinates` and `projective`. Coordinates
are a nonempty list of tagged `integer`, `rational`, or `algebraic_number`
objects; `projective` is a JSON boolean and a projective point cannot have all
zero coordinates. An `algebraic_curve` has exactly `base_field`, `variables`,
`equations`, and `projective`. `base_field` is `"Q"` or a tagged
`number_field`/`field_presentation`; equations are nonempty tagged
`multivariate_polynomial` objects in the declared variable order.

```json
{
  "type": "algebraic_point",
  "value": {
    "coordinates": [
      {"type": "integer", "value": 1},
      {"type": "integer", "value": 2}
    ],
    "projective": false
  }
}
```

### `divisor`

`divisor.value` has exactly `terms`, a list of objects with exactly `point`
and `multiplicity`. Each point is a tagged `algebraic_point` and each
multiplicity is a nonzero JSON integer. Equal points are combined, zero total
multiplicities are removed, and the remaining terms are canonically sorted.

```json
{
  "type": "divisor",
  "value": {
    "terms": [
      {
        "point": {
          "type": "algebraic_point",
          "value": {
            "coordinates": [{"type": "integer", "value": 1}],
            "projective": false
          }
        },
        "multiplicity": 2
      }
    ]
  }
}
```

### `opaque_file`

`opaque_file` records an evaluator-visible file without pretending that its
contents are a parsed mathematical object. Its `value` requires a 64-digit
hexadecimal `sha256` and may optionally contain string `media_type` and
`name` fields.

```json
{
  "type": "opaque_file",
  "value": {
    "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
    "media_type": "application/pdf",
    "name": "certificate.pdf"
  }
}
```

## M23 composition

M23 branch cycles use a tagged `tuple` of tagged `permutation` objects. Image
vectors use the evaluator convention

```text
(g*h)(i) = g(h(i))
```

and not a CAS-specific right-action display convention. A branch-cycle tuple of agent-selected length is structurally:

```text
structured_json
├── permutations: tuple
│   ├── permutation
│   └── ... (one tagged object per entry)
└── class_labels: plain JSON list metadata
```

The M23 checkpoint contract supplies the required degrees, lengths, and
mathematical conditions. This reference defines only how each named object is
serialized; it does not certify product-one, group membership, generation,
braid closure, a cover passport, or a Galois group.
