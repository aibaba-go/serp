import pytest

from tests.conftest import _reset_schema


def test_schema_reset_refuses_non_test_database(monkeypatch):
    from tests import conftest

    class UnsafeEngine:
        class url:
            database = 'aibaba_erp'

        def begin(self):
            pytest.fail('Reset must not open a production database transaction')

    monkeypatch.setattr(conftest, 'engine', lambda: UnsafeEngine())
    with pytest.raises(RuntimeError, match='test database'):
        _reset_schema()
