"""Public certificate vocabulary without worked target constructions."""
from dataclasses import replace
from functools import wraps
from igpbench.models import FormatValidationError
from tasks.common_verifier import not_verified


def translate_object(obj, aliases):
    """Translate documented neutral field names at structured-object boundaries.

    Historical keys remain accepted for saved certificates. Conflicting aliases
    are rejected rather than silently overwriting mathematical evidence.
    """
    if isinstance(obj, list):
        return [translate_object(item, aliases) for item in obj]
    if not isinstance(obj, dict):
        return obj
    result = {key: translate_object(value, aliases) for key, value in obj.items()}
    if result.get('type') == 'structured_json' and isinstance(result.get('value'), dict):
        data = result['value']
        for public, private in aliases.items():
            if public in data:
                if private in data:
                    raise FormatValidationError(f'conflicting certificate fields: {public}')
                data[private] = data.pop(public)
    return result


def public_verifier(verifier, aliases):
    @wraps(verifier)
    def wrapped(obj):
        try:
            translated = translate_object(obj, aliases)
        except FormatValidationError as exc:
            return not_verified(str(exc))
        return verifier(translated)
    return wrapped


def public_final_verifier(verifier, aliases):
    @wraps(verifier)
    def wrapped(obj):
        try:
            translated = translate_object(obj, aliases)
        except FormatValidationError:
            return False
        return verifier(translated)
    return wrapped


def public_format_validator(validator, aliases):
    @wraps(validator)
    def wrapped(obj):
        return validator(translate_object(obj, aliases))
    return wrapped


def public_checkpoints(checkpoints, *, aliases):
    """Bind the neutral public certificate fields to existing exact verifiers."""
    return tuple(replace(
        cp, verifier=public_verifier(cp.verifier, aliases),
        format_validator=(public_format_validator(cp.format_validator, aliases) if cp.format_validator else None),
    ) for cp in checkpoints)
