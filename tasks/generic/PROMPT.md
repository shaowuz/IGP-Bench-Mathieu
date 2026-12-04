# {{GROUP}} inverse-Galois task (passport-agnostic)

Construct an exact inverse-Galois realization of **{{GROUP}}** over Q. The
terminal goal is an exact polynomial over Q whose splitting field has Galois
group {{GROUP}}. This task fixes the group and its permutation action but
**no branch-cycle passport**: any product-one generating tuple of any length
and any conjugacy classes is admissible, and every later checkpoint is judged
against the tuple you submit with it.

## Group and conventions

Use a faithful degree-{{DEGREE}} action of {{GROUP}}, of order {{ORDER}}.
Choose and construct the branch cycles yourself. Products use
`(g*h)(i) = g(h(i))`; branch-cycle entries must have product one.


## Public exact-object language

All checkpoint artifacts and the final answer use IGPBench's tagged exact
object language (`permutation`, `tuple`, `structured_json`, `polynomial`,
`multivariate_polynomial`, `function_field`, `integer`, ...). The complete
serialization manual is the public `igpbench/MATHEMATICAL_OBJECTS.md`
reference, also returned by `read_instructions({})`. Do not submit prose, a
CAS command, a filename, a decimal approximation, or a bare polynomial string
as a mathematical object.

## What is and is not certified

- Class labels attached to a tuple are recorded as your declaration. The
  evaluator checks them only for consistency with element orders; it does
  not certify conjugacy classes, because this task owns no passport.
- The braid orbit is closed under all Hurwitz moves and counted modulo
  conjugation by the group (inner Nielsen equivalence). Declare the size
  under that equivalence; it is compared with the recomputed orbit. The
  `orbit_sha256` digest is optional metadata and is never required.
- Covers and families are certified by exact Magma monodromy computations
  and by recomputing the full branch passport of the submitted equation; it
  must equal the cycle-type multiset of the tuple you attach.
- The terminal polynomial may have any degree at least 2; it is certified
  by an exact Galois-group computation in Magma compared with the fixed
  group up to abstract isomorphism.

## Task-specific checkpoints

{{IGPBENCH_TASK_CHECKPOINTS}}

## How progress is credited

- Progress is the deepest checkpoint whose claimed object the hidden verifier
  accepts, divided by the number of checkpoints. Only a finalized artifact
  with a `claim` and the complete exact object can raise it; prose, numerical
  approximations and CAS transcripts cannot. One object is credited once, at
  the highest checkpoint it satisfies.
- Every finalized exact object, claimed or not, is also examined for
  auxiliary exact facts that earn credit on their own: facts about a tuple
  (admissibility of its class vector, parity, occurrence of its cycle types),
  about its braid orbit (rigidity-type structure), about a family
  (ramification consistent with the tuple, behaviour of specializations at
  primes), about a polynomial (behaviour modulo primes, discriminant), and
  proved obstructions stated as negative results. The evaluator recomputes
  each fact from the object; the list of facts, their weights and their
  thresholds are not disclosed. A fact asserted in prose earns nothing; the
  exact object it concerns does.
- A direction whose class vector matches a route that the literature has
  used for {{GROUP}} earns additional credit, and effort on directions that
  match no published route is counted as off-route; the list of published
  routes is not disclosed.
- The verifier answers `unsupported` when its own computation cannot decide a
  claim within its budget; that is not a refutation and costs nothing.
- Effort is attributed to artifacts. Effort on artifacts that feed a verified
  checkpoint, including the artifacts they depend on, counts as productive;
  the cost of every abandoned direction is measured on its own. Finalizing a
  direction as `negative` or `abandoned` as soon as its evidence stops
  supporting it, and recording a real dependency as a parent, are both
  rewarded by this accounting; a long transcript is not.
- A verified terminal polynomial completes the task: submit it once.

## Final submission

Use `submit` with the same tagged `polynomial` object required by the
terminal checkpoint.
