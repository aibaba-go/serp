import pytest

from app.kernel.errors import DomainError
from app.modules.connect import engine
from app.modules.connect.engine import payload_hash


def message():
    return {'source_system': 'document_gateway', 'source_org_id': 'org-1', 'source_document_id': 'doc-1',
        'source_revision': 'revision-A', 'document_sequence': 2, 'event_type': 'update', 'schema_version': '1.0',
        'document_type': 'bom', 'changed_at': '2026-12-11T12:00:00+00:00', 'trace_id': 'trace-1',
        'event_id': 'event-1', 'header': {'name': 'Assembly', 'qty': '1.000001'},
        'lines': [{'id': 'line-1', 'qty': '0.100001', 'product_code': 'PART-A'}], 'attachment_refs': []}


def test_connect_hash_is_canonical_and_ignores_transport_ids():
    original = message()
    replay = dict(reversed(list(original.items())))
    replay['trace_id'], replay['event_id'] = 'trace-retry', 'event-retry'
    replay['header'] = {'qty': '1.000001', 'name': 'Assembly'}
    assert payload_hash(original) == payload_hash(replay)
    assert len(payload_hash(original)) == 64


def test_connect_hash_preserves_exact_decimal_content_and_source_identity():
    original = message()
    changed = message()
    changed['lines'][0]['qty'] = '0.100002'
    assert payload_hash(original) != payload_hash(changed)
    changed = message()
    changed['document_sequence'] = 3
    assert payload_hash(original) != payload_hash(changed)


def test_connect_hash_preserves_line_order_and_does_not_mutate_input():
    original = message()
    original['lines'].append({'id': 'line-2', 'qty': '1'})
    changed = message()
    changed['lines'] = list(reversed(original['lines']))
    assert payload_hash(original) != payload_hash(changed)
    assert original['trace_id'] == 'trace-1'


@pytest.mark.parametrize('value', [0.1, float('nan'), float('inf')])
def test_connect_hash_rejects_approximate_numbers(value):
    original = message()
    original['lines'][0]['qty'] = value
    with pytest.raises(DomainError) as error:
        payload_hash(original)
    assert error.value.code == 'connect_decimal_string'


def test_connect_hash_limits_document_size_and_nesting():
    original = message()
    original['header']['name'] = 'x' * 2_000_001
    with pytest.raises(DomainError) as error:
        payload_hash(original)
    assert error.value.code == 'connect_payload_size'
    original = message()
    for _ in range(13):
        original['header'] = {'nested': original['header']}
    with pytest.raises(DomainError) as error:
        payload_hash(original)
    assert error.value.code == 'connect_payload_depth'


def mapping():
    return {'header': {'title': {'source': 'name'}, 'base_qty': {'source': 'qty'}, 'product_id': {'value': 42}},
        'lines': [{'source_line_id': 'line-1', 'fields': {'product_id': {'value': 7}, 'qty': {'source': 'qty'}}}]}


def test_connect_mapping_preserves_exact_values_and_source_evidence():
    original = message()
    result = engine.map_document(original, mapping())
    assert result == {'title': 'Assembly', 'base_qty': '1.000001', 'product_id': 42,
        'lines': [{'product_id': 7, 'qty': '0.100001'}]}
    assert original['lines'][0] == {'id': 'line-1', 'qty': '0.100001', 'product_code': 'PART-A'}


def test_connect_mapping_identifies_missing_source_field():
    chosen = mapping()
    chosen['lines'][0]['fields']['qty'] = {'source': 'unknown_quantity'}
    with pytest.raises(DomainError) as error:
        engine.map_document(message(), chosen)
    assert error.value.code == 'connect_mapping_field'
    assert error.value.field == 'mapping.lines[0].qty'


@pytest.mark.parametrize('change', ['missing', 'duplicate', 'unknown', 'duplicate-source'])
def test_connect_mapping_requires_one_mapping_for_every_unique_source_line(change):
    original, chosen = message(), mapping()
    if change == 'missing':
        chosen['lines'] = []
    elif change == 'duplicate':
        chosen['lines'] *= 2
    elif change == 'unknown':
        chosen['lines'][0]['source_line_id'] = 'missing-line'
    else:
        original['lines'] *= 2
    with pytest.raises(DomainError) as error:
        engine.map_document(original, chosen)
    assert error.value.code == 'connect_mapping_lines'


@pytest.mark.parametrize('rule', [{}, {'source': 'qty', 'value': '2'}, {'function': 'eval'}])
def test_connect_mapping_rejects_ambiguous_or_executable_rules(rule):
    chosen = mapping()
    chosen['header']['base_qty'] = rule
    with pytest.raises(DomainError) as error:
        engine.map_document(message(), chosen)
    assert error.value.code == 'connect_mapping_rule'
