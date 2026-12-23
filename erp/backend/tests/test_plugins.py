import ast
import importlib.util
from pathlib import Path

import pytest


@pytest.mark.parametrize('optional,count', [([], 7), (['BOM', 'PLAN', 'MFG', 'ROUTE', 'RFQ', 'COST'], 13),
    (['BOQ', 'RFQ', 'PROJECT', 'COST'], 11), (['BOM', 'PLAN', 'MFG', 'ROUTE', 'RFQ', 'COST', 'BOQ', 'PROJECT'], 15)],
    ids=['BASE', 'MANUFACTURING', 'PROJECT', 'HYBRID'])
def test_standard_compositions_have_exact_dependencies_and_no_implicit_plugins(optional, count):
    from app.kernel.plugin import Registry
    base = ['CORE', 'MASTER', 'STOCK', 'PURCHASE', 'TRADE', 'SETTLE', 'ANALYTICS']
    registry = Registry().load(base + optional)
    assert set(registry.ids) == set(base + optional) and len(registry.ids) == count
    assert all(dependency in registry.ids for manifest in registry.modules for dependency in manifest.requires)
    assert not set(registry.ids) & {'QUALITY', 'SUBCON', 'CONNECT', 'SAIFLOW'}
    if 'MFG' not in optional:
        assert registry.get('MFG') is None and registry.get('PLAN') is None
    if 'BOQ' not in optional:
        assert registry.get('BOQ') is None and registry.get('PROJECT') is None


def test_modules_use_only_public_cross_module_contracts():
    root = Path(__file__).resolve().parents[1] / 'app' / 'modules'
    violations = []
    for path in root.rglob('*.py'):
        relative = path.relative_to(root)
        if len(relative.parts) < 2:
            continue
        owner = relative.parts[0]
        package = 'app.modules.' + '.'.join(relative.parts[:-1])
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            names = []
            if isinstance(node, ast.ImportFrom):
                module = importlib.util.resolve_name('.' * node.level + (node.module or ''), package) if node.level else node.module
                names = [module]
            elif isinstance(node, ast.Import):
                names = [n.name for n in node.names]
            for name in names:
                parts = (name or '').split('.')
                if parts[:2] == ['app', 'modules'] and len(parts) >= 3 and parts[2] != owner:
                    if len(parts) < 4 or parts[3] != 'contracts':
                        violations.append(f'{relative}:{node.lineno}: {name}')
    assert not violations, '\n'.join(violations)


def test_additive_manufacturing_upgrade_supports_previous_module_metadata_and_optional_runtime(admin):
    from copy import deepcopy
    from sqlalchemy import text
    from app.kernel.config import get_settings
    from app.kernel.db import engine
    from app.kernel.plugin import Registry

    spec = importlib.util.spec_from_file_location('update_erp', Path(__file__).resolve().parents[3] / 'deploy/update_erp.py')
    update = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(update)
    enabled = get_settings().module_ids
    legacy_ids = [module for module in enabled if module not in ('MFG', 'ROUTE', 'RFQ', 'COST', 'BOQ', 'PROJECT', 'QUALITY', 'CONNECT', 'SUBCON')]
    full = Registry().load(enabled)
    current = {manifest.id: manifest.version for manifest in full.modules}
    previous = {module: '1.0.0' for module in legacy_ids}
    try:
        with engine().begin() as conn:
            for module, version in update.rollback_versions(previous, current).items():
                conn.execute(text('UPDATE core_module SET version=:version WHERE id=:module'), {'version': version, 'module': module})
        legacy = Registry().load(legacy_ids)
        legacy.modules = deepcopy(legacy.modules)
        for manifest in legacy.modules:
            manifest.version = previous[manifest.id]
            if manifest.id == 'STOCK':
                manifest.migrations = manifest.migrations[:4]
            if manifest.id == 'PLAN':
                manifest.migrations = manifest.migrations[:3]
        legacy.install()
        assert legacy.get('MFG') is None
        assert not any(permission.startswith('mfg.') for permission in legacy.permissions)
        with engine().connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_name='mfg_order'")).scalar_one() == 1
            assert conn.execute(text("SELECT count(*) FROM core_migration WHERE module='PLAN'")).scalar_one() == 5
            assert conn.execute(text("SELECT count(*) FROM information_schema.columns WHERE table_name='plan_run' AND column_name='include_project' AND is_nullable='NO'")).scalar_one() == 1
            assert conn.execute(text("SELECT version FROM core_module WHERE id='PLAN'")).scalar_one() == '1.0.0'
    finally:
        full.install()
    assert 'mfg.execute' in admin.get('/auth/me')['permissions']
