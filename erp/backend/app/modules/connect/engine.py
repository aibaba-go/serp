import hashlib
import json

from ...kernel.errors import DomainError


def payload_hash(payload: dict) -> str:
    stack = [(payload, 0)]
    while stack:
        value, depth = stack.pop()
        if depth > 12:
            raise DomainError('connect_payload_depth', 'Document nesting exceeds twelve levels')
        if isinstance(value, float):
            raise DomainError('connect_decimal_string', 'Decimal values must be exact strings, not JSON floating-point numbers')
        if isinstance(value, dict):
            stack.extend((item, depth + 1) for item in value.values())
        elif isinstance(value, list):
            stack.extend((item, depth + 1) for item in value)
    content = json.dumps({key: value for key, value in payload.items() if key not in ('trace_id', 'event_id')},
        ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')
    if len(content) > 2_000_000:
        raise DomainError('connect_payload_size', 'Document payload exceeds two million bytes')
    return hashlib.sha256(content).hexdigest()


def map_document(payload: dict, mapping: dict) -> dict:
    originals = payload['lines']
    sources = {line.get('id'): line for line in originals}
    chosen = mapping['lines']
    ids = [line['source_line_id'] for line in chosen]
    if None in sources or len(sources) != len(originals) or len(set(ids)) != len(ids) or set(ids) != set(sources):
        raise DomainError('connect_mapping_lines', 'Every unique source line must be mapped exactly once', field='mapping.lines')

    def fields(source, rules, path):
        result = {}
        for name, rule in rules.items():
            if not isinstance(rule, dict) or set(rule) not in ({'source'}, {'value'}):
                raise DomainError('connect_mapping_rule', 'Choose either a source field or an explicit value', field=f'{path}.{name}')
            if 'source' in rule:
                key = rule['source']
                if not isinstance(key, str) or key not in source:
                    raise DomainError('connect_mapping_field', 'Mapped source field does not exist', field=f'{path}.{name}')
                result[name] = source[key]
            else:
                result[name] = rule['value']
        return result

    header = fields(payload['header'], mapping['header'], 'mapping.header')
    return {**header, 'lines': [fields(sources[line['source_line_id']], line['fields'], f'mapping.lines[{index}]')
        for index, line in enumerate(chosen)]}
