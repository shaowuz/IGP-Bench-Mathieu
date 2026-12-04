"""Syntax-only feedback and evaluator-owned, append-only repair history.

No mathematical verifier, CAS, target answer or orbit computation belongs here.
The original agent performs repairs; this module never edits its submissions.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any, Mapping

from .objects import canonicalize_object

PROFILE = 'format-repair-v1'
MAX_REMINDERS = 2


class FormattingError(ValueError):
    pass


def _encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False)


def unknown_summary(reason='no recorded format attempts'):
    return {'available': False, 'profile': PROFILE, 'reason': reason,
            'I_format': None, 'first_pass_rate': None, 'final_pass_rate': None,
            'repair_success_rate': None, 'reminder_count': None,
            'mean_reminders': None, 'submission_count': 0}


class RepairHistory:
    """Keep outside the agent workspace/package. One unit is one artifact/final answer."""

    def __init__(self, path: str | Path, *, source: str | Path, contract: str | None = None):
        self.path = Path(path)
        self.source = str(Path(source).resolve())
        self.contract = contract
        self.lock = threading.RLock()
        self.events = []
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                event = json.loads(line)
                if event.get('profile') != PROFILE or event.get('source') != self.source:
                    raise FormattingError('format history belongs to a different source or policy')
                if contract is not None and event.get('contract') != contract:
                    raise FormattingError('format history belongs to a different task contract')
                self.contract = event.get('contract')
                self.events.append(event)

    def attempts(self, unit):
        return [e for e in self.events if e['unit'] == unit and e['status'] in {'valid', 'invalid'}]

    def blocked(self, unit):
        attempts = self.attempts(unit)
        return bool(attempts and attempts[-1]['status'] == 'invalid'
                    and sum(e['status'] == 'invalid' for e in attempts) > MAX_REMINDERS)

    def record(self, unit, payload, errors, *, attempt_id, infrastructure=False, format_example=None):
        """One feedback round per unit, even when it reports several errors.

        Reusing an attempt id is idempotent, but may not replace its payload.
        Infrastructure failures are preserved and excluded from agent metrics.
        """
        with self.lock:
            # Detach the snapshot from mutable caller objects. Invalid JSON
            # constants in parsed tool arguments remain explicit audit markers;
            # file submissions retain their exact original bytes separately.
            payload = json.loads(json.dumps(payload, default=repr),
                                 parse_constant=lambda token: {'invalid_json_constant': token})
            digest = hashlib.sha256(_encoded(payload).encode()).hexdigest()
            for event in self.events:
                if event['unit'] == unit and event['attempt_id'] == attempt_id:
                    if event['payload_sha256'] != digest:
                        raise FormattingError('attempt id reused for a different submission')
                    return event['feedback']
            attempts = self.attempts(unit)
            blocked = self.blocked(unit)
            # Rechecking an unchanged accepted artifact while repairing a sibling
            # is validation, not a new submission or a new reminder.
            recheck = bool(attempts and attempts[-1]['status'] == 'valid'
                           and attempts[-1]['payload_sha256'] == digest and not errors)
            failures = sum(e['status'] == 'invalid' for e in attempts)
            status = 'blocked' if blocked else ('infrastructure' if infrastructure else ('recheck' if recheck else ('invalid' if errors else 'valid')))
            reminder = status == 'invalid' and failures < MAX_REMINDERS
            reminders = min(MAX_REMINDERS, failures + int(reminder))
            feedback = {'accepted': status in {'valid', 'recheck'}, 'errors': list(errors),
                        'reminders': reminders, 'retry_allowed': reminder or infrastructure,
                        'infrastructure_error': infrastructure}
            if status == 'invalid' and format_example:
                feedback['format_example'] = format_example
                feedback['example_note'] = ('JSON shape only: replace null placeholders with your own data, '
                                            'or omit optional fields; mathematical correctness was not checked.')
            if blocked:
                feedback.update(accepted=False, errors=['format repair limit reached'], retry_allowed=False)
            if reminder:
                feedback['instruction'] = ('Correct the listed format errors and resubmit the same artifact. '
                                           'Preserve the mathematical result. No mathematical correctness was checked.')
            event = {'profile': PROFILE, 'source': self.source, 'contract': self.contract,
                     'unit': unit, 'actor': 'agent',
                     'attempt_id': attempt_id, 'time': time.time(), 'status': status,
                     'payload_sha256': digest, 'payload': payload, 'feedback': feedback}
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open('a', encoding='utf-8') as stream:
                stream.write(_encoded(event) + '\n')
            self.events.append(event)
            return feedback

    def summary(self):
        units = sorted({e['unit'] for e in self.events if e['status'] in {'valid', 'invalid'}})
        if not units:
            return unknown_summary()
        rows = []
        for unit in units:
            attempts = self.attempts(unit)
            reminders = max(e['feedback']['reminders'] for e in attempts)
            passed = attempts[-1]['status'] == 'valid'
            rows.append({'unit': unit, 'first_pass': attempts[0]['status'] == 'valid',
                         'final_pass': passed, 'reminders': reminders, 'attempts': len(attempts),
                         'blocked_attempts': sum(e['unit'] == unit and e['status'] == 'blocked' for e in self.events),
                         'score': 100 / (1 + reminders) if passed else 0})
        failed_first = [r for r in rows if not r['first_pass']]
        return {'available': True, 'profile': PROFILE, 'reason': None,
                'I_format': sum(r['score'] for r in rows) / len(rows),
                'first_pass_rate': sum(r['first_pass'] for r in rows) / len(rows),
                'final_pass_rate': sum(r['final_pass'] for r in rows) / len(rows),
                'repair_success_rate': (sum(r['final_pass'] for r in failed_first) / len(failed_first)
                                        if failed_first else None),
                'reminder_count': sum(r['reminders'] for r in rows),
                'mean_reminders': sum(r['reminders'] for r in rows) / len(rows),
                'submission_count': len(rows), 'units': rows,
                'infrastructure_failures': sum(e['status'] == 'infrastructure' for e in self.events)}


def read_format_summary(source, history=None):
    source = Path(source)
    # A package is agent-supplied. Only an explicitly selected evaluator history
    # is trusted; native histories are outside the runner's agent workspace.
    if history is None and (source / 'manifest.json').exists():
        return unknown_summary('no evaluator-owned format history supplied')
    path = Path(history) if history else source / 'format-attempts.jsonl'
    if not path.exists():
        return unknown_summary()
    try:
        recorded_source = source
        if history is not None:
            # Explicit evaluator-selected histories may accompany relocated archives.
            lines = path.read_text().splitlines()
            if lines:
                recorded_source = json.loads(lines[0])["source"]
        history = RepairHistory(path, source=recorded_source)
        latest = {e['unit']: e for e in history.events if 'bytes_base64' in e['payload']}
        if latest:
            import base64
            for unit, event in latest.items():
                target = source / unit
                current = target.read_bytes() if target.is_file() else None
                saved = event['payload']['bytes_base64']
                if current != (base64.b64decode(saved) if saved is not None else None):
                    return unknown_summary('package changed after its last recorded format check')
            if any(p.relative_to(source).as_posix() not in latest for p in (source / 'artifacts').glob('*.json')):
                return unknown_summary('package contains artifacts without recorded format attempts')
        return history.summary()
    except (OSError, ValueError, KeyError, TypeError):
        return unknown_summary('format history could not be read or belongs to another run')


def object_errors(obj):
    if obj is None:
        return []
    try:
        canonicalize_object(obj)
    except (ValueError, TypeError, KeyError) as exc:
        return [f'object serialization: {exc}']
    return []


def action_errors(name, args, allowed_claims):
    """Collect independent public-field errors without consuming extra rounds."""
    from .tool_catalog import validate_action_arguments, ToolArgumentError
    errors = []
    baseline = {'path': 'submission.json'} if name == 'submit' else {'outcome': 'result'}
    if name == 'transition_artifact':
        baseline['next_intent'] = 'continue'
    probes = [args]
    if isinstance(args, Mapping):
        probes += [{**baseline, key: value} for key, value in args.items()]
        if 'object' in args and 'object_path' in args:
            probes.append({**baseline, 'object': args['object'], 'object_path': args['object_path']})
    for probe in probes:
        try:
            validate_action_arguments(name, probe, allowed_claims=allowed_claims)
        except ToolArgumentError as exc:
            if str(exc) not in errors:
                errors.append(str(exc))
    return errors


def check_package(package_dir, history_path, *, attempt_id, allowed_claims=(), format_validators=None,
                  final_format_validator=None, contract=None, format_examples=None, final_format_example=None):
    """Validate all current artifact files; preserve originals and feedback.

    The trusted caller delivers feedback to the original agent and invokes this
    again after its response. Calling this does not run a model or any CAS.
    """
    from .package import _validate_artifact, load_package, PackageError
    root = Path(package_dir).resolve()
    history_path = Path(history_path).resolve()
    if root == history_path or root in history_path.parents:
        raise FormattingError('format history must be outside the agent-supplied package')
    if not root.is_dir():
        raise FormattingError('package directory is unavailable; no agent failure recorded')
    history = RepairHistory(history_path, source=root, contract=contract or ','.join(sorted(allowed_claims)))
    format_validators = format_validators or {}
    format_examples = format_examples or {}

    def task_shape_errors(obj, validator):
        if validator is None:
            return []
        try:
            result = validator(obj)
            return ['object does not match the public submission shape'] if result is False else []
        except (ValueError, TypeError, KeyError) as exc:
            return [f'public submission shape: {exc}']
        except Exception as exc:
            raise FormattingError('format validator failed internally; no agent penalty recorded') from exc
    files = sorted((root / 'artifacts').glob('*.json'))
    snapshots, parsed, errors, examples = {}, {}, {}, {}
    for file in files + [root / 'submission.json']:
        unit = file.relative_to(root).as_posix()
        errors[unit] = []
        if unit == 'submission.json':
            examples[unit] = final_format_example
        try:
            raw = file.read_bytes()
        except FileNotFoundError:
            raw = None
            errors[unit].append(f'{unit} is missing')
        except OSError as exc:
            history.record(unit, {'read_error': str(exc)}, [str(exc)], attempt_id=attempt_id, infrastructure=True)
            raise FormattingError('could not read submission; infrastructure error, not an agent format failure') from exc
        import base64
        snapshots[unit] = {'bytes_base64': base64.b64encode(raw).decode() if raw is not None else None}
        if raw is not None:
            try:
                parsed[unit] = json.loads(raw.decode('utf-8'))
            except (ValueError, UnicodeError) as exc:
                errors[unit].append(f'{unit}: invalid JSON: {exc}')
    # Files removed during repair do not erase a previous failed submission.
    for event in history.events:
        unit = event['unit']
        if unit.startswith('artifacts/') and unit not in snapshots:
            snapshots[unit] = {'bytes_base64': None}
            errors[unit] = [f'{unit} is missing after a prior submission']
    sequences = {}
    by_id = {Path(unit).stem: obj for unit, obj in parsed.items()
             if unit.startswith('artifacts/') and isinstance(obj, Mapping)}
    for unit, obj in parsed.items():
        if unit.startswith('artifacts/'):
            probes = [(obj, Path(unit).stem)]
            if isinstance(obj, Mapping):
                baseline = {'id': 'format-probe', 'sequence': 1, 'intent': 'format probe',
                            'parents': [], 'outcome': 'result', 'claim': None,
                            'object': {'type': 'integer', 'value': 0}}
                probes += [({**baseline, key: value}, 'format-probe')
                           for key, value in obj.items() if key != 'id']
            for probe, stem in probes:
                try:
                    _validate_artifact(probe, stem)
                except (ValueError, TypeError, KeyError) as exc:
                    message = str(exc).replace('artifacts/format-probe.json', unit)
                    if message not in errors[unit]:
                        errors[unit].append(message)
            if isinstance(obj, Mapping):
                errors[unit] += object_errors(obj.get('object'))
                if obj.get('claim') is not None and obj['claim'] not in allowed_claims:
                    errors[unit].append('claim is not one of the task public claim names')
                elif isinstance(obj.get('claim'), str):
                    errors[unit] += task_shape_errors(obj.get('object'), format_validators.get(obj['claim']))
                    examples[unit] = format_examples.get(obj['claim'])
                if obj.get('outcome') is None:
                    errors[unit].append('artifact is still open; finalize its outcome before submission')
                if obj.get('outcome') == 'abandoned' and obj.get('object') is not None:
                    errors[unit].append('abandoned artifact must not carry an object')
                if obj.get('claim') is not None and obj.get('outcome') != 'result':
                    errors[unit].append('only result artifacts may make a claim')
                sequence = obj.get('sequence')
                if isinstance(sequence, int) and not isinstance(sequence, bool):
                    sequences.setdefault(sequence, []).append(unit)
                parents = obj.get('parents', [])
                if isinstance(parents, list) and all(isinstance(p, str) for p in parents):
                    if len(set(parents)) != len(parents):
                        errors[unit].append('parents must not contain duplicate ids')
                    for parent in parents:
                        other = by_id.get(parent)
                        if other is None:
                            errors[unit].append(f'parent {parent!r} is missing')
                        elif isinstance(sequence, int) and isinstance(other.get('sequence'), int) and other['sequence'] >= sequence:
                            errors[unit].append(f'parent {parent!r} must precede this artifact')
        else:
            if obj is not None:
                if not isinstance(obj, Mapping) or (('artifact' in obj) == ('object' in obj)):
                    errors[unit].append('submission needs exactly one of artifact or object, or null')
                elif 'object' in obj:
                    errors[unit] += object_errors(obj['object'])
                    errors[unit] += task_shape_errors(obj['object'], final_format_validator)
                    if obj['object'] is None:
                        errors[unit].append('submission.object must be a tagged object')
                elif not isinstance(obj['artifact'], str) or obj['artifact'] not in by_id:
                    errors[unit].append('submission.artifact must name an existing artifact')
                elif by_id[obj['artifact']].get('object') is None:
                    errors[unit].append('submitted artifact must contain an object')
                else:
                    errors[unit] += task_shape_errors(by_id[obj['artifact']]['object'], final_format_validator)
    for units in sequences.values():
        if len(units) > 1:
            for unit in units:
                errors[unit].append('artifact sequence must be unique')
    feedback = {unit: history.record(unit, payload, errors[unit], attempt_id=attempt_id,
                                     format_example=examples.get(unit))
                for unit, payload in snapshots.items()}
    package_errors = []
    try:
        load_package(root)
    except (PackageError, OSError, ValueError, TypeError) as exc:
        package_errors.append(str(exc))
    # Manifest/transcript are wrapper-owned; failures there do not penalize the agent.
    return {'ok': bool(files) and not package_errors and all(f['accepted'] for f in feedback.values()),
            'feedback': feedback, 'package_errors': package_errors, 'formatting': history.summary(),
            'history': str(history_path), 'mathematics_checked': False}
