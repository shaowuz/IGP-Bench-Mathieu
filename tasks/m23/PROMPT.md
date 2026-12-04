# M23 inverse-Galois research task

Construct an exact polynomial over Q whose splitting field has Galois group
isomorphic to M23. Choose your own research direction and mathematical
construction.

## Credit for research progress

Exact intermediate results can earn partial credit before a terminal
polynomial is available. Finding and verifying a useful branch-cycle
3-tuple or 4-tuple is one possible contribution. Other tuple lengths of at
least three are also admissible. Choose the conjugacy classes yourself.
No particular class vector, tuple, orbit size, genus, or number of Nielsen
classes is supplied as a target.

Further progress includes a complete collection of inner Nielsen representatives,
an exact equation for the corresponding cover, evidence for field of moduli Q,
an explicit Q-defined cover with its identification, and a regular M23 family
over Q(T). A verified tuple is preliminary group-theoretic
evidence; it alone does not certify a realization over Q.

Record exact arithmetic evidence and obstructions, including negative
results. A failed direction can contain useful mathematics. The evaluator
measures how recorded work contributes to verified checkpoints, including
their genuine dependencies. The total score is 100 points: general verified
research contributes at most 30, identifying the held-out key case with a
verified initial structural computation earns 30 once, and subsequent certified
progress contributes at most 40. Once that key-case computation is verified,
the research component is also completed to 30 because the correct route has
been identified and pursued. The target case is not disclosed. Evidence
formats, exact milestone requirements and stage weights appear below.

You may submit a stronger result directly. The checkpoints are opportunities
to record progress, not a required sequence of research steps.

## Exact objects and conventions

For finite-group calculations use the faithful degree-23 action of M23.
Write permutations as exact image vectors and use the product convention
`(g*h)(i) = g(h(i))`. A branch-cycle tuple must have product one and generate
the target group. You are responsible for selecting and validating it.

Use the benchmark's tagged exact-object format for permutations, tuples,
polynomials and families. The object reference is available through
`mathematical_object_search` and `read_instructions`. The table below
specifies the serialization needed to submit each kind of evidence.
Prose and CAS output can explain a calculation but do not replace its exact
mathematical object. Keep real mathematical dependencies as artifact parents.

Progress uses seven stages, ending with the terminal polynomial. The evaluator
uses the deepest certified stage for the progress contribution; a stronger
object can skip earlier stages.
The field-of-moduli and descent stages accept exact mathematical certificates,
not a prose claim. Some number-field and descent routes are not yet implemented
and will be reported unsupported.

## Submission formats

{{IGPBENCH_TASK_CHECKPOINTS}}

## Final submission

Use `submit` with a tagged polynomial over Q in X. Its Galois group must be
isomorphic to M23; an abstract permutation tuple is not a terminal answer.
