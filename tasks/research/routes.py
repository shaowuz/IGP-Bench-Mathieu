"""Milestone eligibility uses curated routes in the actual tuple group only."""
from igpbench.routes import routes_for


def eligibility(group):
    accepted, pending, ambient = [], [], []
    for route in routes_for(group):
        # An overgroup's labels cannot be interpreted as labels in its subgroup,
        # even if the strings happen to coincide. A certified pullback needs its
        # own mathematical interface; class-name matching cannot provide it.
        if route.ambient is not None and route.ambient_group != group:
            ambient.append(route)
        elif set(route.flags) - {"derived"} or not route.sources:
            pending.append(route)
        else:
            accepted.append(route)
    return tuple(accepted), tuple(pending), tuple(ambient)


def available_cases(group):
    """All recorded starting cases whose actual tuple group is supported."""
    direct, _, ambient = eligibility(group)
    return direct + tuple(r for r in ambient if r.ambient_group is not None
                          and not (set(r.flags) - {'derived'}) and r.sources)
