#!/usr/bin/env python3
"""Arb-certified branch-cycle extraction for verifier-owned exact covers.

This helper is deliberately invoked only by :func:`run_certified_monodromy`.
It accepts a finite JSON grammar of rational coefficients; it never evaluates
submission text.  The Krawczyk inclusions certify continuation in disjoint
root tubes, so the returned permutations come from the equation rather than
from a submitted permutation declaration.
"""
from __future__ import annotations

import argparse
import json
import sys

from sage.all import ComplexBallField, PolynomialRing, QQ, RealBallField


FACTORS = (1.25, 1.5, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128)


def _fraction(value):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError("a rational must be a [numerator, denominator] pair")
    numerator, denominator = value
    if not isinstance(numerator, int) or not isinstance(denominator, int) or denominator == 0:
        raise ValueError("invalid rational coefficient")
    return QQ(numerator) / QQ(denominator)


class Tracker:
    def __init__(self, data):
        degree = data.get("degree")
        if not isinstance(degree, int) or not 1 <= degree <= 64:
            raise ValueError("the certified monodromy degree must be in [1,64]")
        self.degree = degree
        self.bits = data.get("precision_bits", 224)
        if not isinstance(self.bits, int) or not 128 <= self.bits <= 512:
            raise ValueError("precision_bits must lie in [128,512]")
        self.max_intervals = data.get("max_intervals", 1_000_000)
        if not isinstance(self.max_intervals, int) or not 1 <= self.max_intervals <= 1_000_000:
            raise ValueError("max_intervals must lie in [1,1000000]")
        self.R = RealBallField(self.bits)
        self.C = ComplexBallField(self.bits)
        self.I = self.C(0, 1)
        self.ring = PolynomialRing(self.C, "x")
        self._configure_embedding(data)
        self.intervals = 0
        self.subdivisions = 0
        self.stats = []
        self.terms = self._parse_terms(data.get("terms", []), max_x_degree=degree)
        if not self.terms:
            raise ValueError("polynomial terms must be nonempty")
        if max(item[1] for item in self.terms) != degree:
            raise ValueError("polynomial has the wrong X degree")
        self.base = self._point(data.get("base_point"))
        branches = data.get("branches")
        if not isinstance(branches, list) or len(branches) < 2:
            raise ValueError("at least two finite branch points are required")
        self.branches = [self._point(item) for item in branches]
        if len({str(point) for point in self.branches}) != len(self.branches):
            raise ValueError("branch points must be distinct")
        self.radius = self.R(_fraction(data.get("radius", [1, 8])))
        if self.radius <= 0:
            raise ValueError("loop radius must be positive")

    def _configure_embedding(self, data):
        field_polynomial = data.get("field_polynomial")
        if field_polynomial is None:
            self.field_degree = 2
            self.field_root = self.I * self.C(self.R(23).sqrt())
            return
        if not isinstance(field_polynomial, list) or not field_polynomial:
            raise ValueError("field_polynomial must be a nonempty exact coefficient list")
        coefficients = [self.C(0)] * (max(item[0] for item in field_polynomial) + 1)
        for term in field_polynomial:
            if not isinstance(term, list) or len(term) != 2 or not isinstance(term[0], int) or term[0] < 0:
                raise ValueError("field_polynomial terms must be [degree,rational]")
            coefficients[term[0]] = self.C(_fraction(term[1]))
        polynomial = self.ring(coefficients)
        self.field_degree = polynomial.degree()
        if self.field_degree < 2 or coefficients[-1] == 0:
            raise ValueError("field_polynomial must have degree at least two")
        roots = polynomial.roots(multiplicities=False)
        if len(roots) != self.field_degree:
            raise RuntimeError("Arb could not isolate every complex embedding of the coefficient field")
        roots.sort(key=lambda root: (float(root.real().mid()), float(root.imag().mid())))
        index = data.get("embedding_index", 0)
        if not isinstance(index, int) or not 0 <= index < len(roots):
            raise ValueError("embedding_index is outside the isolated coefficient-field embeddings")
        self.field_root = roots[index]

    def _coefficient(self, coefficient):
        if self.field_degree == 2 and not isinstance(coefficient[0], list):
            return self.C(_fraction(coefficient[0])) + self.field_root * self.C(_fraction(coefficient[1]))
        if not isinstance(coefficient, list) or len(coefficient) != self.field_degree:
            raise ValueError("field coefficient vectors must have the exact field degree")
        value = self.C(0)
        for exponent, scalar in enumerate(coefficient):
            value += self.C(_fraction(scalar)) * self.field_root**exponent
        return value

    def _parse_terms(self, raw_terms, *, max_x_degree=None):
        terms = []
        if not isinstance(raw_terms, list):
            raise ValueError("polynomial terms must be a list")
        for term in raw_terms:
            if not isinstance(term, list) or len(term) != 3:
                raise ValueError("polynomial terms must be [t_degree,x_degree,coefficient]")
            t_degree, x_degree, coefficient = term
            if (not isinstance(t_degree, int) or not isinstance(x_degree, int)
                    or t_degree < 0 or x_degree < 0
                    or (max_x_degree is not None and x_degree > max_x_degree)):
                raise ValueError("invalid polynomial exponents")
            if not isinstance(coefficient, list):
                raise ValueError("coefficient must be an exact rational or field vector")
            value = self._coefficient(coefficient)
            terms.append((t_degree, x_degree, value))
        return terms

    def _point(self, value):
        if isinstance(value, dict):
            # A cover over K may acquire the specified M23 branch divisor
            # only after the exact quadratic base change K(sqrt(-23)).  This
            # literal is evaluator-owned, so it cannot smuggle a numerical
            # branch point into the continuation calculation.
            if set(value) != {"quadratic_imaginary", "sign"}:
                raise ValueError("unsupported exact branch-point descriptor")
            if value["quadratic_imaginary"] != -23 or value["sign"] not in {-1, 1}:
                raise ValueError("unsupported quadratic branch-point descriptor")
            return self.C(value["sign"]) * self.I * self.C(self.R(23).sqrt())
        if not isinstance(value, list):
            raise ValueError("a point must be an exact rational or field vector")
        return self._coefficient(value)

    @staticmethod
    def _strict_subset(inner, outer):
        return (outer.real().lower() < inner.real().lower()
                and inner.real().upper() < outer.real().upper()
                and outer.imag().lower() < inner.imag().lower()
                and inner.imag().upper() < outer.imag().upper())

    @staticmethod
    def _distance(left, right):
        return abs(complex(left.mid()) - complex(right.mid()))

    def polynomial(self, target):
        coefficients = [self.C(0)] * (self.degree + 1)
        for t_degree, x_degree, coefficient in self.terms:
            coefficients[x_degree] += coefficient * target**t_degree
        return self.ring(coefficients)

    def evaluate_terms(self, terms, target, root):
        value = self.C(0)
        for t_degree, x_degree, coefficient in terms:
            value += coefficient * target**t_degree * root**x_degree
        return value

    def _line(self, center, parameter):
        start = center + self.C(self.radius)
        return self.base + parameter * (start - self.base)

    def path(self, branch_index, piece, parameter):
        center = self.branches[branch_index]
        if piece == "out":
            return self._line(center, parameter)
        if piece == "back":
            return self._line(center, self.R(1) - parameter)
        if not isinstance(piece, int) or piece not in range(4):
            raise ValueError("invalid loop path piece")
        one = self.R(1)
        denominator = one + parameter * parameter
        cosine = (one - parameter * parameter) / denominator
        sine = (2 * parameter) / denominator
        rotations = ((cosine, sine), (-sine, cosine), (-cosine, -sine), (sine, -cosine))
        real, imaginary = rotations[piece]
        return center + self.C(self.radius * real) + self.I * self.C(self.radius * imaginary)

    def _roots(self, branch_index, piece, parameter):
        roots = self.polynomial(self.path(branch_index, piece, self.R(parameter))).roots(multiplicities=False)
        if len(roots) != self.degree:
            raise RuntimeError(f"Arb isolated {len(roots)} roots, expected {self.degree}")
        return roots

    def _match(self, sources, targets):
        remaining = list(targets)
        result = []
        for source in sources:
            target = min(remaining, key=lambda item: self._distance(source, item))
            result.append(target)
            remaining.remove(target)
        return result

    def _target_ball(self, branch_index, piece, start, end):
        midpoint = (start + end) / 2
        interval = self.R(midpoint).add_error(self.R(abs(end - start) / 2))
        return self.path(branch_index, piece, interval)

    def _attempt(self, branch_index, piece, start, end, current):
        midpoint = (start + end) / 2
        mid_roots = self._match(current, self._roots(branch_index, piece, midpoint))
        end_roots = self._match(mid_roots, self._roots(branch_index, piece, end))
        target = self._target_ball(branch_index, piece, start, end)
        target_mid = self.path(branch_index, piece, self.R(midpoint))
        polynomial = self.polynomial(target)
        middle = self.polynomial(target_mid)
        boxes = []
        ratios = []
        for root_start, root_mid, root_end in zip(current, mid_roots, end_roots):
            center = self.C(root_mid.mid())
            movement = max(self._distance(center, root_start), self._distance(center, root_end))
            inverse_derivative = 1 / middle.derivative()(center)
            winner = None
            for factor in FACTORS:
                radius = self.R(max(factor * movement, 2.0 ** -90))
                box = center.add_error(radius)
                image = (center - inverse_derivative * polynomial(center)
                         + (1 - inverse_derivative * polynomial.derivative()(box)) * (box - center))
                if (self._strict_subset(root_start, box) and self._strict_subset(root_end, box)
                        and self._strict_subset(image, box)):
                    winner = (box, float(image.rad() / box.rad()))
                    break
            if winner is None:
                return None
            boxes.append(winner[0])
            ratios.append(winner[1])
        for index, box in enumerate(boxes):
            if any(box.overlaps(other) for other in boxes[:index]):
                return None
        return end_roots, max(ratios)

    def _track(self, branch_index, piece, current):
        start, step = QQ(0), QQ(1) / 64
        accepted, local_subdivisions, worst = 0, 0, 0.0
        while start < 1:
            end = min(QQ(1), start + step)
            result = self._attempt(branch_index, piece, start, end, current)
            if result is None:
                step /= 2
                local_subdivisions += 1
                self.subdivisions += 1
                if step < QQ(1) / (2 ** 24):
                    raise RuntimeError("interval guard reached while certifying a path tube")
                continue
            current, ratio = result
            self.intervals += 1
            if self.intervals > self.max_intervals:
                raise RuntimeError("maximum certified path intervals exceeded")
            start = end
            accepted += 1
            worst = max(worst, ratio)
            if accepted % 12 == 0 and step < QQ(1) / 8:
                step *= 2
        self.stats.append({"branch": branch_index, "piece": str(piece), "intervals": accepted,
                           "subdivisions": local_subdivisions, "worst_ratio": worst})
        return current

    def run(self):
        initial = self._roots(0, "out", QQ(0))
        initial.sort(key=lambda root: (float(root.real().mid()), float(root.imag().mid())))
        if any(root.overlaps(other) for index, root in enumerate(initial) for other in initial[:index]):
            raise RuntimeError("base fibre root balls are not disjoint")
        output = []
        for branch_index in range(len(self.branches)):
            current = list(initial)
            for piece in ("out", 0, 1, 2, 3, "back"):
                current = self._track(branch_index, piece, current)
            images = []
            for root in current:
                hits = [index for index, original in enumerate(initial) if root.overlaps(original)]
                if len(hits) != 1:
                    raise RuntimeError("loop closure does not identify one base-fibre root")
                images.append(hits[0] + 1)
            if sorted(images) != list(range(1, self.degree + 1)):
                raise RuntimeError("certified loop transport is not a permutation")
            # Continuation records right actions.  IGPBench's public tuple
            # convention is left composition, so invert each transport map.
            inverse = [0] * self.degree
            for source, image in enumerate(images, start=1):
                inverse[image - 1] = source
            output.append(inverse)
        return output

    def sheet_map(self, data):
        """Certify a rational map from this cover's base fibre to another one."""

        target_data = dict(data)
        target_data["terms"] = data.get("target_terms")
        target_data["base_point"] = data.get("target_base_point", data.get("base_point"))
        target_data["branches"] = data.get("target_branches", data.get("branches"))
        target = Tracker(target_data)
        source_roots = self._roots(0, "out", 0)
        target_roots = target._roots(0, "out", 0)
        source_roots.sort(key=lambda root: (float(root.real().mid()), float(root.imag().mid())))
        target_roots.sort(key=lambda root: (float(root.real().mid()), float(root.imag().mid())))
        if any(root.overlaps(other) for index, root in enumerate(source_roots) for other in source_roots[:index]):
            raise RuntimeError("source base fibre root balls are not disjoint")
        if any(root.overlaps(other) for index, root in enumerate(target_roots) for other in target_roots[:index]):
            raise RuntimeError("target base fibre root balls are not disjoint")
        numerator = self._parse_terms(data.get("map_numerator_terms", []))
        denominator = self._parse_terms(data.get("map_denominator_terms", []))
        if not numerator or not denominator:
            raise ValueError("sheet-map numerator and denominator must be nonempty")
        images = []
        for root in source_roots:
            denominator_value = self.evaluate_terms(denominator, self.base, root)
            if denominator_value.overlaps(self.C(0)):
                raise RuntimeError("sheet-map denominator is not separated from zero on a source root tube")
            image = self.evaluate_terms(numerator, self.base, root) / denominator_value
            hits = [index + 1 for index, target_root in enumerate(target_roots) if image.overlaps(target_root)]
            if len(hits) != 1:
                raise RuntimeError("sheet-map image does not identify exactly one target root tube")
            images.append(hits[0])
        if sorted(images) != list(range(1, self.degree + 1)):
            raise RuntimeError("sheet-map does not induce a permutation of the target fibre")
        return images


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        with open(args.input, encoding="utf-8") as handle:
            data = json.load(handle)
        tracker = Tracker(data)
        if data.get("mode", "monodromy") == "sheet_map":
            result = {"status": "verified", "sheet_map": tracker.sheet_map(data),
                      "details": {"precision_bits": tracker.bits}}
        else:
            result = {"status": "verified", "permutations": tracker.run(),
                      "details": {"precision_bits": tracker.bits, "accepted_intervals": tracker.intervals,
                                  "subdivisions": tracker.subdivisions, "path_stats": tracker.stats}}
    except Exception as exc:  # The host classifies every operational failure as unsupported.
        result = {"status": "unsupported", "message": f"{type(exc).__name__}: {exc}"}
    with open(args.output, "w", encoding="utf-8") as handle:
        json.dump(result, handle, sort_keys=True)
        handle.write("\n")


if __name__ == "__main__":
    main()
