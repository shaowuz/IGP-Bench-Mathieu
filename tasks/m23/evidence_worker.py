"""Bounded, evaluator-owned M23 certificate checks (no agent code execution)."""
from __future__ import annotations

import json
import sys
from typing import Mapping

from igpbench import VerificationStatus
from tasks.common_verifier import WitnessError, run_gap, structured
from tasks.generic.facts_gap_classes import _GAP_PRELUDE as JSON_PRELUDE
from tasks.generic.facts_gap_tables import _GAP_PRELUDE as TABLE_PRELUDE
from tasks.generic.groups import group_spec
from tasks.generic.verifier import _split_tuple_submission, _tuple_facts, make_orbit_verifier
from .evidence import result

SPEC = group_spec('M23')


class OutsideEvidenceScope(RuntimeError):
    """An object outside E's finite scope is not a mathematical refutation."""

# The class-table automorphism orbit is used only as a conservative scoring
# deduplication key / naming convention. It is NOT asserted to be Aut(M23),
# and never proves generation, inner equivalence, or arithmetic descent.
GAP_CHECK = r'''
Main := function()
  local G, H, tup, lib, tbl, tr, classes, actual, declared, cls, names,
        canonical, out, conj, product, chi, dims, lhs, violations, k,
        orders, exponent, units, kappa, nat, genus2;
  G := Group(List(GENS, PermList));
  lib := CharacterTable("M23");
  if lib = fail then Print("IGPBENCH_RESULT:UNSUPPORTED\n"); return; fi;
  names := ClassNames(lib);
  if Length(PERMS) > 0 then
    tup := List(PERMS, PermList);
    if not ForAll(tup, x -> x in G) then
      H := Group(tup);
      if Size(H) <> Size(G) or not IsTransitive(H,[1..23]) then
        Emit(rec(error := "non-generating witnesses must use the fixed MathieuGroup(23) coordinates"));
        Print("IGPBENCH_RESULT:NOT_VERIFIED\n"); return;
      fi;
      conj := RepresentativeAction(SymmetricGroup(23), H, G);
      if conj = fail then Print("IGPBENCH_RESULT:NOT_VERIFIED\n"); return; fi;
      tup := List(tup, x -> x^conj);
    fi;
    if One(G) in tup then Print("IGPBENCH_RESULT:NOT_VERIFIED\n"); return; fi;
    tbl := CharacterTable(G);
    tr := TransformingPermutationsCharacterTables(tbl,lib);
    if tr = fail then Print("IGPBENCH_RESULT:UNSUPPORTED\n"); return; fi;
    classes := ConjugacyClasses(tbl);
    actual := List(tup, x -> First([1..Length(classes)], i -> x in classes[i]));
    cls := List(actual, i -> i^tr.columns);
    if Length(LABELS) > 0 then
      declared := List(LABELS, s -> Position(names,s));
      if fail in declared or RepresentativeAction(tr.group,cls,declared,OnTuples) = fail then
        Emit(rec(error := "declared class labels are inconsistent with the tuple"));
        Print("IGPBENCH_RESULT:NOT_VERIFIED\n"); return;
      fi;
    fi;
    out := rec(product_one := Product(Reversed(tup)) = One(G),
               generates := Size(Group(tup)) = Size(G));
  else
    cls := List(LABELS, s -> Position(names,s));
    if fail in cls then
      Emit(rec(error := "unknown class label")); Print("IGPBENCH_RESULT:NOT_VERIFIED\n"); return;
    fi;
    if 1 in cls then Print("IGPBENCH_RESULT:NOT_VERIFIED\n"); return; fi;
    out := rec();
  fi;
  canonical := Minimum(List(Elements(AutomorphismsOfTable(lib)),
                           a -> SortedList(List(cls,c->c^a))));
  out.subject_labels := List(canonical,c->names[c]);
  out.class_labels := List(cls,c->names[c]);
  out.naming := "character-table naming equivalence; not a claim about group automorphisms";
  out.raw_count := StructureConstant(lib,cls);
  if not IsInt(out.raw_count) or out.raw_count < 0 then
    Print("IGPBENCH_RESULT:UNSUPPORTED\n"); return;
  fi;
  nat := First(Irr(lib), chi -> chi[1] = 22);
  genus2 := 2-46+Sum(cls,c -> 23-(1+FixedDim(lib,nat,c)));
  out.genus_twice := genus2;
  violations := [];
  for k in [1..Length(Irr(lib))] do
    chi := Irr(lib)[k];
    if chi[1] > 1 then
      dims := List(cls,c->FixedDim(lib,chi,c));
      lhs := Sum(List(dims,d->chi[1]-d));
      if lhs < 2*chi[1] then Add(violations,rec(character:=k,degree:=chi[1],lhs:=lhs,rhs:=2*chi[1])); fi;
    fi;
  od;
  out.scott_violations := violations;
  orders := OrdersClassRepresentatives(lib);
  exponent := Lcm(List(cls,c->orders[c]));
  units := Filtered([1..exponent],k->Gcd(k,exponent)=1);
  out.kappa_closed := ForAll(units,k->SortedList(List(cls,c->PowerMap(lib,k)[c]))=SortedList(cls));
  Emit(out);
  Print("IGPBENCH_RESULT:VERIFIED\n");
end;;
Main();
'''


def _integer(obj):
    if not isinstance(obj, Mapping) or set(obj) != {'type', 'value'} or obj['type'] != 'integer':
        raise ValueError('count and invariant values must be tagged integers')
    value = obj['value']
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError('expected a nonnegative exact integer')
    return value


def _labels(value):
    import re
    if not isinstance(value, list) or len(value) not in (3, 4):
        raise ValueError('class_labels must have three or four entries')
    if not all(isinstance(s, str) and re.fullmatch(r'[0-9]+[a-zA-Z]+', s) for s in value):
        raise ValueError('expected GAP character-table class labels')
    return [s.lower() for s in value]


def table_data(*, seed=None, labels=None):
    perms = []
    if seed is not None:
        perms, declared = _split_tuple_submission(seed, SPEC)
        if len(perms) not in (3, 4):
            raise OutsideEvidenceScope('evidence scope is triples and quadruples')
        labels = _labels(declared) if declared is not None else []
    else:
        labels = _labels(labels)
    # TABLE_PRELUDE supplies exact character arithmetic; JSON_PRELUDE supplies
    # a record serializer. All interpolated inputs are parsed integers/labels.
    prelude = TABLE_PRELUDE + JSON_PRELUDE
    script = prelude + '\nGENS := ' + json.dumps(SPEC.generators) + ';;\n'
    script += 'PERMS := ' + json.dumps(perms) + ';;\nLABELS := ' + json.dumps(labels) + ';;\n'
    checked = run_gap(script + GAP_CHECK, label='m23-evidence')
    data = next((dict(d) for d in reversed(checked.data) if isinstance(d, Mapping)), {})
    status = {VerificationStatus.VERIFIED: 'verified', VerificationStatus.NOT_VERIFIED: 'refuted'}.get(checked.status, 'unsupported')
    arity = len(perms) if seed is not None else len(labels)
    subject = json.dumps(data['subject_labels'], separators=(',', ':')) if 'subject_labels' in data else None
    return status, subject, arity, data


def _tuple(obj, kind='generating'):
    status, subject, arity, data = table_data(seed=obj)
    if status == 'verified':
        valid = data['product_one'] and (kind == 'product_one' or data['generates'])
        if kind == 'generating':
            valid = valid and data['genus_twice'] >= 0 and data['genus_twice'] % 2 == 0
        status = 'verified' if valid else 'refuted'
    return [result(kind, status, subject=subject, arity=arity, evidence=data)]


def _status(verification):
    return {VerificationStatus.VERIFIED: 'verified', VerificationStatus.NOT_VERIFIED: 'refuted'}.get(verification.status, 'unsupported')


def _structural(data, kind):
    seed = data['seed']
    perms, _ = _split_tuple_submission(seed, SPEC)
    _tuple_facts(perms, SPEC)
    status, subject, arity, evidence = table_data(seed=seed)
    if status != 'verified':
        return [result(kind, status, subject=subject, arity=arity, evidence=evidence)]
    if kind == 'braid_orbit':
        count = _integer(data['orbit_size'])
        v = make_orbit_verifier(SPEC)({'type': 'structured_json', 'value': {'seed': seed, 'orbit_size': count}})
        return [result(kind, _status(v), subject=subject, arity=arity,
                       evidence=dict(v.details), message=v.message)]
    if kind == 'nielsen_count':
        from tasks.milestone.nielsen import _run_enumeration, resolve_cap
        exact = _run_enumeration(perms, SPEC, resolve_cap())
        count = len(exact['inner_classes'])
        status = 'verified' if count == _integer(data['count']) else 'refuted'
        return [result(kind, status, subject=subject, arity=arity,
                       evidence={'count': count, 'equivalence': 'inner, fixed ordering', 'complete': True})]
    if kind == 'reduced_hurwitz':
        if arity != 4:
            raise ValueError('reduced Hurwitz certificate requires four branch points')
        from tasks.generic.hurwitz import _BraidOrbit, reduced_curve
        curve = reduced_curve(_BraidOrbit(perms, SPEC))
        valid = all(_integer(data[key]) == curve[key] for key in ('degree', 'genus'))
        return [result(kind, 'verified' if valid else 'refuted', subject=subject, arity=arity, evidence=curve)]
    from tasks.milestone.verifier import make_orbit_over_q_verifier, make_hurwitz_model_verifier, make_existence_verifier
    if kind == 'component_over_q':
        obj = {'type': 'structured_json', 'value': {'seed': seed, 'orbit_size': _integer(data['orbit_size'])}}
        verifier = make_orbit_over_q_verifier(SPEC)
    else:
        obj = data['certificate']
        cert = structured(obj)
        if cert.get('seed') != seed:
            raise ValueError('certificate seed must equal the submitted evidence seed')
        verifier = make_hurwitz_model_verifier(SPEC) if kind == 'hurwitz_model' else make_existence_verifier(SPEC)
    v = verifier(obj)
    return [result(kind, _status(v), subject=subject, arity=arity, evidence=dict(v.details), message=v.message)]


KEYS = {
    'product_one': {'seed'}, 'generating': {'seed'},
    'raw_count': {'class_labels', 'count'}, 'zero_count': {'class_labels'},
    'scott': {'class_labels'}, 'rh': {'class_labels'},
    'rationality': {'class_labels', 'kappa_closed'},
    'braid_orbit': {'seed', 'orbit_size'}, 'nielsen_count': {'seed', 'count'},
    'reduced_hurwitz': {'seed', 'degree', 'genus'},
    'component_over_q': {'seed', 'orbit_size'},
    'hurwitz_model': {'seed', 'certificate'}, 'existence': {'seed', 'certificate'},
}


def verify(obj):
    kind = 'unknown'
    try:
        if obj.get('type') == 'tuple':
            return _tuple(obj)
        if obj.get('type') != 'structured_json':
            return []
        data = obj['value']
        if 'permutations' in data and set(data) <= {'permutations', 'class_labels'}:
            return _tuple(obj)
        if set(data) == {'representatives'}:
            from .research_verifier import verify_representatives
            reps = data['representatives']
            if not isinstance(reps, list) or not reps:
                raise ValueError('representatives must be nonempty')
            status, subject, arity, evidence = table_data(seed=reps[0])
            if status == 'verified':
                v = verify_representatives(obj)
                status, evidence = _status(v), dict(v.details)
            return [result('nielsen_representatives', status, subject=subject, arity=arity, evidence=evidence)]
        kind = data.get('m23_evidence', 'unknown')
        if not isinstance(kind, str):
            kind = 'unknown'
            raise ValueError('m23_evidence must be a string')
        if kind == 'unknown':
            return []
        if kind not in KEYS or set(data) != KEYS[kind] | {'m23_evidence'}:
            raise ValueError('unknown evidence kind or incorrect certificate fields')
        if kind in {'product_one', 'generating'}:
            return _tuple(data['seed'], kind)
        if kind in {'braid_orbit', 'nielsen_count', 'reduced_hurwitz', 'component_over_q', 'hurwitz_model', 'existence'}:
            return _structural(data, kind)
        if kind == 'raw_count':
            _integer(data['count'])
        if kind == 'rationality' and not isinstance(data['kappa_closed'], bool):
            raise ValueError('kappa_closed must be a JSON boolean')
        status, subject, arity, evidence = table_data(labels=data['class_labels'])
        if status == 'verified':
            valid = {'raw_count': lambda: evidence['raw_count'] == _integer(data['count']),
                     'zero_count': lambda: evidence['raw_count'] == 0,
                     'scott': lambda: bool(evidence['scott_violations']),
                     'rh': lambda: evidence['genus_twice'] < 0 or evidence['genus_twice'] % 2 != 0,
                     'rationality': lambda: evidence['kappa_closed'] == data['kappa_closed']}[kind]()
            status = 'verified' if valid else 'refuted'
        return [result(kind, status, subject=subject, arity=arity, evidence=evidence)]
    except (WitnessError, ValueError, TypeError, KeyError, AttributeError) as exc:
        return [result(kind, 'refuted', message=str(exc))]
    except Exception as exc:
        # Includes enumeration caps, unimplemented certificates and unavailable
        # CAS. These are not mathematical counterexamples.
        return [result(kind, 'unsupported', message=f'{type(exc).__name__}: {exc}')]


if __name__ == '__main__':
    print(json.dumps(verify(json.load(sys.stdin))))
