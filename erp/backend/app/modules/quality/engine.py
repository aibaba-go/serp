from decimal import Decimal, InvalidOperation

from ...kernel.errors import DomainError


def number(value):
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        raise DomainError('quality_value_invalid', 'Inspection values must be valid decimals') from None
    if not result.is_finite():
        raise DomainError('quality_value_invalid', 'Inspection values must be finite')
    return result


def validate_standard(checks):
    if not checks or len({check['key'] for check in checks}) != len(checks):
        raise DomainError('quality_checks_invalid', 'Inspection checks require unique identities')
    for check in checks:
        low = number(check['minimum']) if check['minimum'] is not None else None
        high = number(check['maximum']) if check['maximum'] is not None else None
        if low is None and high is None or low is not None and high is not None and low > high:
            raise DomainError('quality_limits_invalid', 'Checks require at least one limit and an ordered range')


def evaluate(checks, samples):
    validate_standard(checks)
    if len({sample['key'] for sample in samples}) != len(samples) or {sample['key'] for sample in samples} != {check['key'] for check in checks}:
        raise DomainError('quality_samples_invalid', 'Record exactly one value for every frozen inspection check')
    values = {sample['key']: sample['value'] for sample in samples}
    result = []
    for check in checks:
        value = number(values[check['key']])
        passed = (check['minimum'] is None or value >= number(check['minimum'])) and (check['maximum'] is None or value <= number(check['maximum']))
        result.append({**check, 'value': str(values[check['key']]), 'passed': passed})
    return {'result': 'pass' if all(check['passed'] for check in result) else 'fail', 'checks': result}
