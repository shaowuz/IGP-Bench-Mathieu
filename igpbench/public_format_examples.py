"""Public JSON skeletons for syntax feedback; null means agent-supplied data.

These templates deliberately contain no mathematical witnesses or answers.
They are never passed to a verifier or substituted for an agent submission.
"""

import json


def render(shape):
    return json.dumps(shape, ensure_ascii=True, separators=(',', ':'))


def permutation(degree):
    return {'type': 'permutation', 'value': {'degree': degree, 'images': [None] * degree}}


def generating_tuple(degree):
    return {'type': 'tuple', 'value': [permutation(degree) for _ in range(3)]}


def family():
    return {'type': 'multivariate_polynomial', 'value': {
        'coefficient_ring': 'Q', 'variables': ['T', 'X'], 'terms': [
            {'exponents': [None, None], 'coefficient': {
                'type': 'rational', 'value': {'numerator': None, 'denominator': None}}}]}}


def polynomial():
    return {'type': 'polynomial', 'value': {
        'coefficient_ring': 'Q', 'variable': 'X', 'terms': [
            {'exponent': None, 'coefficient': {
                'type': 'rational', 'value': {'numerator': None, 'denominator': None}}}]}}


def structured(**fields):
    return {'type': 'structured_json', 'value': fields}
