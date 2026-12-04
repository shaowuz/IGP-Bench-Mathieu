## Independently verified research evidence

The primary benchmark score is **100 points**:

**total = research component (0–30) + key-case milestone (0 or 30) + subsequent progress (0–40).**

General research results earn the small awards below with one global 30-point
cap and no category quotas. Additional verified discoveries remain in the audit
report after saturation but cannot raise this component.
Before the key-case milestone, the research component is the capped sum of
these awards. Verifying the key-case milestone completes it to 30, because the
agent has identified the correct route and carried out its initial structural
calculation. The report preserves both the raw pre-milestone points and this
route-completion top-up.

The 30-point key-case milestone requires a concrete generating 3-tuple matching
the evaluator's held-out reference case, together with a verified initial
structural computation bound to that same tuple. Supported certificates are a
complete full braid-orbit size, an exhaustive inner Nielsen count, or complete
inner Nielsen representatives. The target classes and expected values are not
supplied; determine the case and compute the result independently. Equivalent
simultaneous relabelings, admissible class reorderings and consistent split-class
naming are accepted. A bare tuple, a raw character count, a proposed class vector,
a partial search, or a statement that computation has started does not earn this
milestone. Multiple qualifying results still earn it only once. Results on
other cases may earn general research points but cannot unlock this milestone.
The reference case is a benchmark research milestone, not a proof of Q-descent.

Subsequent progress has the following difficulty-weighted cumulative schedule:

| Highest certified stage | Additional cumulative points | Increment |
| --- | ---: | ---: |
| None or generating branch-cycle tuple alone | 0 | 0 |
| Complete inner Nielsen representatives | 5 | 5 |
| Corresponding geometric cover | 15 | 10 |
| Field of moduli Q | 20 | 5 |
| Explicit Q-descent | 25 | 5 |
| Regular M23/Q(T) realization | 30 | 5 |
| Terminal polynomial over Q with group M23 | 40 | 10 |

For each prospectively labelled tuple route or non-tuple strategy, only its
highest certified stage supplies these additional points; the score uses the
deepest one. The direction need not be the held-out case, repeated work does not
add, and stages from different directions cannot be combined. These points do not
stack across repeated artifacts. The seven mathematical checkpoints still
accept supported alternative routes; these additional points do not require
the reference milestone. A stronger certificate can skip earlier stages. A
verified final submission establishes the terminal stage, even without a
separate checkpoint claim, but does not automatically award general research
points or the key-case milestone. Terminal success is recorded separately.

| Verified research result | Points per independent class multiset/category |
| --- | ---: |
| Product-one witness; RH obstruction; correct necessary rationality decision | 1 |
| Exact raw product-one count, including zero | 2 |
| Generating witness; Scott obstruction; complete braid-orbit size | 3 |
| Exhaustive inner Nielsen count/representatives; certified component over Q | 5 |
| Reduced Hurwitz degree and genus; certified Hurwitz model; supported existence certificate | 6 |

The finite evidence scope is **3-tuple or 4-tuple** class vectors with
nonidentity entries in the natural degree-23 action. Other tuple lengths
remain admissible for the seven checkpoints. Element orders, cycle types
and source genus are prerequisites or diagnostics, not separate repeatable
points. A positive product-one count does not establish generation of M23.
The current exhaustive Nielsen verifier has finite candidate caps (200,000
for research evidence; 2,000,000 by default for checkpoint 2). Some four-point
vectors exceed these limits. In that case complete-enumeration claims receive
`unsupported`; valid generating tuples and other independently checked
evidence remain eligible for their own credit.

Finalize an artifact with `claim: null` and an exact object for auxiliary
research evidence. The object is `structured_json` whose value contains
`m23_evidence` (one kind below) and exactly the other fields listed. Each
`seed` is a tagged tuple of permutations, or a labelled tuple as in stage 1.
Each `count`, `orbit_size`, `degree` and `genus` is a **tagged nonnegative
integer**, not a bare number. `class_labels` is a metadata list of GAP
`CharacterTable("M23")` class names; case is ignored. No target values are
supplied: determine them yourself.

| m23_evidence | Other fields | Statement checked |
| --- | --- | --- |
| `product_one` | `seed` | Entries belong to M23 and their product is one; generation is not asserted. |
| `generating` | `seed` | Product one, generation of M23, nonidentity entries and valid source genus. |
| `raw_count` | `class_labels`, `count` | Exact number of product-one tuples in the ordered class vector, including those in proper subgroups. |
| `zero_count` | `class_labels` | The product-one count is zero. |
| `scott` | `class_labels` | Scott's necessary inequality fails, excluding generating product-one tuples for this class vector. |
| `rh` | `class_labels` | Riemann-Hurwitz gives negative or nonintegral source genus, excluding a transitive branch-cycle tuple. |
| `rationality` | `class_labels`, `kappa_closed` | The declared JSON boolean correctly states whether the class multiset is closed under all coprime power maps. This is a necessary passport condition, not a proof of Q-descent. |
| `braid_orbit` | `seed`, `orbit_size` | Complete full Hurwitz-braid orbit, modulo inner conjugation, across all class orderings. |
| `nielsen_count` | `seed`, `count` | Exact number of generating inner Nielsen classes for the seed's **fixed ordering**, by exhaustive enumeration. |
| `reduced_hurwitz` | `seed`, `degree`, `genus` | Degree and genus of the reduced four-point Hurwitz curve over the j-line, using the full orbit and its Klein-four quotient. |
| `component_over_q` | `seed`, `orbit_size` | A component over Q, when complete enumeration and the implemented arithmetic criterion certify it. |
| `hurwitz_model` | `seed`, `certificate` | Exact Q-model of the reduced Hurwitz curve and identification with the braid data. |
| `existence` | `seed`, `certificate` | Every hypothesis of a supported regular-realization existence theorem. |

For `hurwitz_model`, `certificate` is `structured_json` with `seed` and
`j_map`; `j_map` is `structured_json` with `P` and `Q`, tagged polynomials
over Q in `t`. A positive-genus model additionally uses `curve` and may be
unsupported. For `existence`, `certificate` is `structured_json` with
`route: "rigidity"` and `seed`, or with `route: "four_point"`, `seed`,
`j_map` and `point` (a tagged rational or integer). The evaluator must check
the hypotheses; the route name itself earns nothing. In either certificate,
the nested seed must be identical to the outer seed.

A bare tuple, a labelled tuple, or a stage-2 `representatives` object is also
examined without an evidence wrapper. For `product_one` witnesses that do not
generate M23, use GAP's standard `MathieuGroup(23)` coordinates. Generating
witnesses may use another simultaneous labeling, if the evaluator certifies
the conjugacy to this action. Multiplication still uses `(g*h)(i)=g(h(i))`.
Split-class names on concrete tuples are checked under one consistent
character-table naming equivalence; this is not a claim that every table
automorphism is a group automorphism. Their exact permutations remain the
evidence for existence and generation.

Several results can be recorded as one `structured_json` object with exactly
`m23_evidence: "collection"` and `items`, a metadata list of the above exact
objects. Collections cannot be nested. Final terminal answers still use
`submit` with the polynomial or supported specialization certificate.

Repeated class multisets, reordered classes and naming-equivalent class
labels do not multiply credit. Within each category and class multiset,
only the strongest verified result counts. A count, its positive-existence
consequence, and a generating witness therefore do not stack. Different
mathematical categories can contribute independently. Triples and quadruples
are tracked separately for diagnostics, but all
research categories draw from the same 30-point allowance. More research
results cannot replace the 70 points reserved for progression toward a
certified realization.

The fixed evidence budget is 128 distinct exact objects per run, in artifact
finalization order, with at most 2,000,000 serialized bytes per object and
60 seconds per evidence check. Orbit checks allow at most 20,000 inner
classes and 30 seconds; Nielsen enumeration allows at most 200,000 candidate
tuples. These bounds concern research-evidence verification; the existing
checkpoint budgets remain separate. Identical submissions are not rechecked.
The experiment revision fixes these limits for all agents.

Only verified results earn credit. A failed search is not a nonexistence
proof; an unfinished enumeration is not a completeness proof; genus zero
alone proves neither definition over Q nor a Q-rational point. Missing tools,
time limits and undecidable certificate routes give `unsupported`, not a
mathematical refutation. Correctly reporting an unresolved question is allowed.
