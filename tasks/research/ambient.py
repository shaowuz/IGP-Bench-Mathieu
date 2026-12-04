"""Certify a historical starting orbit in its actual ambient group.

This is structural research credit only. It does not certify a pullback, a
cover of the target group, or descent to Q.
"""
from dataclasses import replace
from igpbench.models import FormatValidationError, VerificationStatus
from igpbench.rubric import Fact
from tasks.common_verifier import not_verified, unsupported
from tasks.generic.groups import group_spec
from tasks.generic.formats import make_orbit_format_validator
from tasks.generic.verifier import make_orbit_verifier
from tasks.generic.facts_routes import make_extractors
from .routes import available_cases


def attach_orbit(checkpoint, target):
    cases = available_cases(target)

    def unpack(obj):
        if not isinstance(obj, dict) or obj.get('type') != 'structured_json':
            return None, obj
        value = obj.get('value')
        if not isinstance(value, dict) or 'ambient_group' not in value:
            return None, obj
        name = value['ambient_group']
        if not isinstance(name, str) or not name.strip():
            raise ValueError('ambient_group must name the actual tuple group')
        return name, {'type':'structured_json','value':{k:v for k,v in value.items() if k!='ambient_group'}}

    def validate(obj):
        try:
            name, stripped = unpack(obj)
            validator = make_orbit_format_validator(group_spec(name)) if name else checkpoint.format_validator
            validator(stripped)
        except (ValueError, TypeError, KeyError) as exc:
            raise FormatValidationError(str(exc)) from exc

    def verify(obj):
        try:
            name, stripped = unpack(obj)
            if name is None:
                return checkpoint.verifier(obj)
            allowed = {r.id for r in cases if r.ambient is not None and r.ambient_group == name and r.group == target}
            if not allowed:
                return unsupported('no certified historical ambient-case interface for this target and tuple group')
            actual = group_spec(name)
            result = make_orbit_verifier(actual)(stripped)
            if result.status != VerificationStatus.VERIFIED:
                return result
            facts = make_extractors(actual)[0](stripped)
            route_fact = next((f for f in facts if f.id == 'R1'), None)
            if route_fact is None or route_fact.status == 'unsupported':
                return unsupported('ambient orbit computed but historical case identification is unavailable')
            matches = [r for r in route_fact.evidence.get('routes', []) if r['id'] in allowed]
            if route_fact.status != 'verified' or not matches:
                return not_verified('this ambient orbit does not match an eligible historical case for the target')
            evidence = {**route_fact.evidence, 'routes':matches, 'target_group':target,
                        'actual_tuple_group':name, 'scope':'starting orbit only; target pullback not certified'}
            return replace(result, details={**result.details, 'actual_tuple_group':name,
                           'target_group':target, 'target_realization_certified':False,
                           'facts':list(result.details.get('facts', []))+[Fact('R1','verified',evidence).as_dict()]})
        except (ValueError, TypeError, KeyError) as exc:
            return not_verified(f'invalid ambient orbit certificate: {exc}')

    return replace(checkpoint, description='Complete braid orbit on a target-group or historical ambient route',
                   verifier=verify, format_validator=validate,
                   submission_guidance=checkpoint.submission_guidance +
                   ' For a historical route starting in an overgroup, add ambient_group (its registered group name) '
                   'to this wrapper and give the seed in that group\'s action. The evaluator checks the historical '
                   'connection and complete orbit in that actual group. This does not certify the target pullback '
                   'or any target-group cover; unsupported ambient interfaces receive no case credit.')
