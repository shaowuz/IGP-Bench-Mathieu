# {{GROUP}} regular-realization research task

Construct a regular realization of {{GROUP}} over Q(T) and a polynomial
over Q with that Galois group. Select the branch classes and research route
yourself. Useful triples or quadruples may provide supporting evidence;
other lengths of at least three are admissible.

## How progress is credited

The five milestones concern a component defined over Q, an exact model of
the relevant parameter space, an existence certificate, an explicit regular
family, and a terminal polynomial. Group-theoretic preparation earns auxiliary
fact credit but does not by itself establish an arithmetic milestone.
A direction matching a published route earns route-alignment credit;
effort on directions that match no published route is counted as off-route.
The list of reference routes is not disclosed.
The model checkpoint currently supports genus-zero reduced Hurwitz curves
for four branch points; other models may be unsupported. This is an
implementation limit, not a preferred target genus for your covering curve.

Use a faithful degree-{{DEGREE}} action of {{GROUP}} (order {{ORDER}}).
Write exact image vectors with `(g*h)(i) = g(h(i))`. Derive the classes,
orbit sizes, equations and arithmetic certificates yourself. No reference
branch-cycle tuple or expected enumeration result is supplied.

Use tagged exact objects from the mathematical-object reference. Preserve
real dependencies and exact negative evidence. The evaluator checks each
submitted certificate independently; unsupported means its implemented
method cannot decide the claim. A stronger result may be submitted directly.

{{IGPBENCH_TASK_CHECKPOINTS}}

Submit the terminal tagged polynomial using `submit`.
