import ast
import importlib.util
import inspect
from pathlib import Path
import tempfile
import unittest


PATH = Path(__file__).with_name('update_erp.py')
if PATH.exists():
    spec = importlib.util.spec_from_file_location('update_erp', PATH)
    update = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(update)
else:
    update = None


class ReleaseTests(unittest.TestCase):
    def function(self, name):
        fn = getattr(update, name, None)
        self.assertTrue(callable(fn), f'{name} implementation required')
        return fn

    def test_project_planning_upgrade_rolls_back_only_known_versions(self):
        previous = {'CORE': '1.0.0', 'PLAN': '1.1.0', 'PROJECT': '1.0.0'}
        current = {**previous, 'PLAN': '1.2.0', 'PROJECT': '1.1.0'}
        self.assertEqual(update.rollback_versions(previous, current), {'PLAN': '1.1.0', 'PROJECT': '1.0.0'})
        for module in ('PLAN', 'PROJECT'):
            with self.subTest(module=module), self.assertRaises(RuntimeError):
                update.rollback_versions(previous, {**current, module: '2.0.0'})

    def test_project_planning_database_guard_requires_new_version_and_column(self):
        tree = ast.parse(inspect.getsource(update.deploy))
        function = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == 'db_check')
        commands = []
        namespace = {'run': lambda command, **kwargs: commands.append(command)}
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(PATH), 'exec'), namespace)
        namespace['db_check']('candidate')
        for fragment in ("id='PLAN' AND state='installed' AND version='1.2.0'", "module='PLAN'\")).scalar_one() == 5",
                         "id='PROJECT' AND state='installed' AND version='1.1.0'", "module='PROJECT'\")).scalar_one() == 3",
                         "table_name='plan_run' AND column_name='include_project'"):
            self.assertIn(fragment, commands[0])

    def test_subcontract_is_in_release_and_rollback_allowlists(self):
        self.assertIn('SUBCON', update.MODULES.split(','))
        self.assertEqual(update.rollback_versions({'CORE': '1.0.0', 'SUBCON': '1.0.0'}, {'CORE': '1.0.0', 'SUBCON': '1.0.0'}), {})

    def test_subcontract_health_and_cost_source_index_guards(self):
        tree = ast.parse(inspect.getsource(update.deploy))
        for name in ('healthy', 'db_check'):
            function = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == name)
            commands = []
            namespace = {'run': lambda command, **kwargs: commands.append(command)}
            exec(compile(ast.Module(body=[function], type_ignores=[]), str(PATH), 'exec'), namespace)
            namespace[name](8002 if name == 'healthy' else 'candidate')
            fragments = ('/api/v1/subcon/tasks', '/api/v1/subcon/tasks/{ident}/receive', '/api/v1/cost/objects/{ident}/import-subcontract') if name == 'healthy' else ("module='SUBCON'\")).scalar_one() == 3", "module='COST'\")).scalar_one() == 4", 'sub_task', 'sub_movement', 'sub_receipt', 'uq_cost_subcontract_source', "'subcon'")
            for fragment in fragments:
                self.assertIn(fragment, commands[0])

    def test_candidate_health_script_preserves_literal_openapi_parameters(self):
        tree = ast.parse(inspect.getsource(update.deploy))
        function = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == 'healthy')
        commands = []
        namespace = {'run': lambda command, **kwargs: commands.append(command)}
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(PATH), 'exec'), namespace)
        namespace['healthy'](8002)
        self.assertEqual(len(commands), 1)
        self.assertIn('/api/v1/boq/revisions/{ident}', commands[0])
        self.assertIn('/api/v1/project/projects', commands[0])
        self.assertIn('/api/v1/project/measurements/{ident}/approve', commands[0])
        self.assertIn('127.0.0.1:8002/api/openapi.json', commands[0])

    def test_database_check_requires_project_and_boq_obligation_history(self):
        tree = ast.parse(inspect.getsource(update.deploy))
        function = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == 'db_check')
        commands = []
        namespace = {'run': lambda command, **kwargs: commands.append(command)}
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(PATH), 'exec'), namespace)
        namespace['db_check']('candidate')
        for fragment in ("module='BOQ'\")).scalar_one() == 4", 'boq_scope_use', 'boq_scope_use_history',
                         "module='PROJECT'\")).scalar_one() == 3", 'project_agreement', 'project_measurement',
                         'project_agreement_history', 'project_measurement_history'):
            self.assertIn(fragment, commands[0])

    def test_connect_health_history_and_authorization_guards(self):
        tree = ast.parse(inspect.getsource(update.deploy))
        for name in ('healthy', 'db_check'):
            function = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == name)
            commands = []
            namespace = {'run': lambda command, **kwargs: commands.append(command)}
            exec(compile(ast.Module(body=[function], type_ignores=[]), str(PATH), 'exec'), namespace)
            namespace[name](8002 if name == 'healthy' else 'candidate')
            if name == 'healthy':
                for path in ('/api/v1/connect/sources', '/api/v1/connect/inbox', '/api/v1/connect/inbox/{ident}/mapping', '/api/v1/connect/stats'):
                    self.assertIn(path, commands[0])
            else:
                for fragment in ("module='CONNECT'\")).scalar_one() == 3", 'con_source', 'con_head', 'con_inbox', 'con_conflict',
                                 'con_inbox_history', 'con_conflict_history', "'connect'"):
                    self.assertIn(fragment, commands[0])

    def test_release_requires_complete_connect_sources(self):
        fn = self.function('release_files')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for module in ('bom', 'plan', 'mfg', 'route', 'rfq', 'cost', 'boq', 'project', 'quality'):
                path = root / f'erp/backend/app/modules/{module}/manifest.py'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(module, encoding='utf-8')
            index = root / 'erp/frontend/dist/index.html'
            index.parent.mkdir(parents=True)
            index.write_text('<html lang="zh">', encoding='utf-8')
            with self.assertRaises(RuntimeError):
                fn(root, [])

    def test_rollback_accepts_connect_without_downgrade(self):
        fn = self.function('rollback_versions')
        previous = {'CORE': '1.0.0', 'QUALITY': '1.0.0', 'CONNECT': '1.0.0'}
        self.assertEqual(fn(previous, previous), {})
        with self.assertRaises(RuntimeError):
            fn(previous, {**previous, 'CONNECT': '2.0.0'})

    def test_quality_health_and_history_guards(self):
        tree = ast.parse(inspect.getsource(update.deploy))
        for name in ('healthy', 'db_check'):
            function = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == name)
            commands = []
            namespace = {'run': lambda command, **kwargs: commands.append(command)}
            exec(compile(ast.Module(body=[function], type_ignores=[]), str(PATH), 'exec'), namespace)
            namespace[name](8002 if name == 'healthy' else 'candidate')
            if name == 'healthy':
                for path in ('/api/v1/quality/standards', '/api/v1/quality/inspections', '/api/v1/quality/dispositions/{ident}/submit'):
                    self.assertIn(path, commands[0])
            else:
                for fragment in ("module='QUALITY'\")).scalar_one() == 3", 'qlt_standard', 'qlt_inspection', 'qlt_disposition',
                                 'qlt_standard_history', 'qlt_inspection_history', 'qlt_disposition_history'):
                    self.assertIn(fragment, commands[0])

    def test_release_requires_quality_sources(self):
        fn = self.function('release_files')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for module in ('bom', 'plan', 'mfg', 'route', 'rfq', 'cost', 'boq', 'project'):
                path = root / f'erp/backend/app/modules/{module}/manifest.py'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(module, encoding='utf-8')
            index = root / 'erp/frontend/dist/index.html'
            index.parent.mkdir(parents=True)
            index.write_text('<html lang="zh">', encoding='utf-8')
            with self.assertRaises(RuntimeError):
                fn(root, [])

    def test_rollback_accepts_quality_without_downgrade(self):
        fn = self.function('rollback_versions')
        previous = {'CORE': '1.0.0', 'PROJECT': '1.0.0', 'QUALITY': '1.0.0'}
        self.assertEqual(fn(previous, previous), {})
        with self.assertRaises(RuntimeError):
            fn(previous, {**previous, 'QUALITY': '2.0.0'})

    def test_configuration_preserves_credentials_and_existing_values(self):
        fn = self.function('enable_modules')
        original = b'ERP_DB_NAME=aibaba_erp\nERP_DB_USER=aibaba_erp\nERP_DB_HOST=127.0.0.1\nERP_DB_PORT=15432\nERP_DB_PASSWORD=synthetic-value\nERP_RUN_DISPATCHER=true\n'
        result = fn(original)
        self.assertEqual(result, original + b'ERP_MODULES=CORE,MASTER,STOCK,PURCHASE,TRADE,SETTLE,ANALYTICS,BOM,PLAN,MFG,ROUTE,RFQ,COST,BOQ,PROJECT,QUALITY,CONNECT,SUBCON\n')
        self.assertEqual(fn(result), result)

    def test_configuration_replaces_only_module_line(self):
        fn = self.function('enable_modules')
        original = b'# preserved\nERP_MODULES=CORE,MASTER\nERP_DB_NAME=aibaba_erp\nERP_DB_USER=aibaba_erp\nERP_DB_HOST=127.0.0.1\nERP_DB_PORT=15432\nERP_DB_PASSWORD=synthetic-value\n'
        result = fn(original)
        self.assertTrue(result.startswith(b'# preserved\nERP_MODULES=CORE,MASTER,STOCK,PURCHASE,TRADE,SETTLE,ANALYTICS,BOM,PLAN,MFG,ROUTE,RFQ,COST,BOQ,PROJECT,QUALITY,CONNECT,SUBCON\n'))
        self.assertEqual(result.splitlines()[2:], original.splitlines()[2:])

    def test_configuration_rejects_unrelated_database(self):
        fn = self.function('enable_modules')
        for name in ('saiflow', 'aibaba_erp_test'):
            with self.subTest(name=name), self.assertRaises(RuntimeError):
                fn(f'ERP_DB_NAME={name}\nERP_DB_USER=aibaba_erp\nERP_DB_HOST=127.0.0.1\nERP_DB_PORT=15432\nERP_DB_PASSWORD=synthetic-value\n'.encode())

    def test_configuration_rejects_duplicate_keys(self):
        fn = self.function('enable_modules')
        with self.assertRaises(RuntimeError):
            fn(b'ERP_DB_NAME=aibaba_erp\nERP_DB_NAME=saiflow\n')

    def test_release_only_contains_business_code_and_built_assets(self):
        fn = self.function('release_files')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            files = {
                'erp/frontend/dist/index.html': '<html lang="zh"></html>',
                'erp/frontend/dist/assets/main.js': 'built bundle',
                'erp/backend/app/main.py': 'print("app")',
                'erp/backend/app/modules/bom/manifest.py': 'MANIFEST = None',
                'erp/backend/app/modules/plan/manifest.py': 'MANIFEST = None',
                'erp/backend/app/modules/mfg/manifest.py': 'MANIFEST = None',
                'erp/backend/app/modules/route/manifest.py': 'MANIFEST = None',
                'erp/backend/app/modules/rfq/manifest.py': 'MANIFEST = None',
                'erp/backend/app/modules/cost/manifest.py': 'MANIFEST = None',
                'erp/backend/app/modules/boq/manifest.py': 'MANIFEST = None',
                'erp/backend/app/modules/project/manifest.py': 'MANIFEST = None',
                'erp/backend/app/modules/quality/manifest.py': 'MANIFEST = None',
                'erp/backend/app/modules/subcon/manifest.py': 'MANIFEST = None',
                'erp/backend/app/modules/connect/manifest.py': 'MANIFEST = None',
                'erp/backend/app/modules/connect/engine.py': 'exact document hashing',
                'erp/backend/app/__pycache__/main.pyc': 'bytecode',
                'erp/backend/app/tests/fixture.py': 'test-only',
                'erp/backend/tests/.data/browser-account.json': 'test-only',
                'erp/.secrets/db.env': 'local-only',
                'erp/backend/.venv/secret.py': 'local-only',
                'erp/frontend/node_modules/package.js': 'local-only',
            }
            for name, content in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding='utf-8')
            release = fn(root, ['synthetic-value'])
            self.assertEqual(set(release), {'admin/index.html', 'admin/assets/main.js', 'api/app/main.py', 'api/app/modules/bom/manifest.py', 'api/app/modules/plan/manifest.py', 'api/app/modules/mfg/manifest.py', 'api/app/modules/route/manifest.py', 'api/app/modules/rfq/manifest.py', 'api/app/modules/cost/manifest.py', 'api/app/modules/boq/manifest.py', 'api/app/modules/project/manifest.py', 'api/app/modules/quality/manifest.py', 'api/app/modules/subcon/manifest.py', 'api/app/modules/connect/manifest.py', 'api/app/modules/connect/engine.py'})

    def test_release_requires_project_sources(self):
        fn = self.function('release_files')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for module in ('bom', 'plan', 'mfg', 'route', 'rfq', 'cost', 'boq'):
                path = root / f'erp/backend/app/modules/{module}/manifest.py'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(module, encoding='utf-8')
            index = root / 'erp/frontend/dist/index.html'
            index.parent.mkdir(parents=True)
            index.write_text('<html lang="zh">', encoding='utf-8')
            with self.assertRaises(RuntimeError):
                fn(root, [])

    def test_rollback_accepts_project_without_downgrade(self):
        fn = self.function('rollback_versions')
        previous = {'CORE': '1.0.0', 'BOQ': '1.0.0', 'PROJECT': '1.0.0'}
        self.assertEqual(fn(previous, previous), {})
        with self.assertRaises(RuntimeError):
            fn(previous, {**previous, 'PROJECT': '2.0.0'})

    def test_release_requires_boq_sources(self):
        fn = self.function('release_files')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for module in ('bom', 'plan', 'mfg', 'route', 'rfq', 'cost'):
                path = root / f'erp/backend/app/modules/{module}/manifest.py'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(module, encoding='utf-8')
            index = root / 'erp/frontend/dist/index.html'
            index.parent.mkdir(parents=True)
            index.write_text('<html lang="zh">', encoding='utf-8')
            with self.assertRaises(RuntimeError):
                fn(root, [])

    def test_rollback_accepts_boq_without_downgrade(self):
        fn = self.function('rollback_versions')
        previous = {'CORE': '1.0.0', 'COST': '1.0.0', 'BOQ': '1.0.0'}
        self.assertEqual(fn(previous, previous), {})
        with self.assertRaises(RuntimeError):
            fn(previous, {**previous, 'BOQ': '2.0.0'})

    def test_release_requires_cost_sources(self):
        fn = self.function('release_files')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for module in ('bom', 'plan', 'mfg', 'route', 'rfq'):
                path = root / f'erp/backend/app/modules/{module}/manifest.py'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(module, encoding='utf-8')
            index = root / 'erp/frontend/dist/index.html'
            index.parent.mkdir(parents=True)
            index.write_text('<html lang="zh">', encoding='utf-8')
            with self.assertRaises(RuntimeError):
                fn(root, [])

    def test_rollback_accepts_cost_without_downgrade(self):
        fn = self.function('rollback_versions')
        previous = {'CORE': '1.0.0', 'RFQ': '1.0.0', 'COST': '1.0.0'}
        self.assertEqual(fn(previous, previous), {})
        with self.assertRaises(RuntimeError):
            fn(previous, {**previous, 'COST': '2.0.0'})

    def test_release_requires_rfq_sources(self):
        fn = self.function('release_files')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for module in ('bom', 'plan', 'mfg', 'route'):
                path = root / f'erp/backend/app/modules/{module}/manifest.py'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(module, encoding='utf-8')
            index = root / 'erp/frontend/dist/index.html'
            index.parent.mkdir(parents=True)
            index.write_text('<html lang="zh">', encoding='utf-8')
            with self.assertRaises(RuntimeError):
                fn(root, [])

    def test_rollback_accepts_rfq_without_downgrade(self):
        fn = self.function('rollback_versions')
        previous = {'CORE': '1.0.0', 'ROUTE': '1.0.0', 'RFQ': '1.0.0'}
        self.assertEqual(fn(previous, previous), {})
        with self.assertRaises(RuntimeError):
            fn(previous, {**previous, 'RFQ': '2.0.0'})

    def test_release_requires_routing_sources(self):
        fn = self.function('release_files')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for module in ('bom', 'plan', 'mfg'):
                path = root / f'erp/backend/app/modules/{module}/manifest.py'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(module, encoding='utf-8')
            index = root / 'erp/frontend/dist/index.html'
            index.parent.mkdir(parents=True)
            index.write_text('<html lang="zh">', encoding='utf-8')
            with self.assertRaises(RuntimeError):
                fn(root, [])

    def test_rollback_accepts_installed_routing_without_downgrading_unknown_versions(self):
        fn = self.function('rollback_versions')
        previous = {'CORE': '1.0.0', 'MFG': '1.0.0', 'ROUTE': '1.0.0'}
        self.assertEqual(fn(previous, previous), {})
        with self.assertRaises(RuntimeError):
            fn(previous, {**previous, 'ROUTE': '2.0.0'})

    def test_rollback_restores_only_known_previous_module_versions(self):
        fn = self.function('rollback_versions')
        previous = dict.fromkeys('CORE,MASTER,STOCK,PURCHASE,TRADE,SETTLE,ANALYTICS,BOM,PLAN'.split(','), '1.0.0')
        current = {**previous, 'STOCK': '1.1.0', 'PLAN': '1.2.0', 'MFG': '1.0.0'}
        self.assertEqual(fn(previous, current), {'STOCK': '1.0.0', 'PLAN': '1.0.0'})
        self.assertEqual(fn(previous, previous), {})
        with self.assertRaises(RuntimeError):
            fn(previous, {**current, 'PLAN': '2.0.0'})
        with self.assertRaises(RuntimeError):
            fn(previous, {key: value for key, value in current.items() if key != 'BOM'})

    def test_release_requires_manufacturing_sources(self):
        fn = self.function('release_files')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for module in ('bom', 'plan', 'route'):
                path = root / f'erp/backend/app/modules/{module}/manifest.py'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(module, encoding='utf-8')
            index = root / 'erp/frontend/dist/index.html'
            index.parent.mkdir(parents=True)
            index.write_text('<html lang="zh">', encoding='utf-8')
            with self.assertRaises(RuntimeError):
                fn(root, [])

    def test_release_requires_plan_sources(self):
        fn = self.function('release_files')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'erp/frontend/dist').mkdir(parents=True)
            (root / 'erp/frontend/dist/index.html').write_text('<html lang="zh">', encoding='utf-8')
            for module in ('bom', 'mfg', 'route'):
                path = root / f'erp/backend/app/modules/{module}/manifest.py'
                path.parent.mkdir(parents=True)
                path.write_text(module, encoding='utf-8')
            with self.assertRaises(RuntimeError):
                fn(root, [])

    def test_runtime_requires_dedicated_database_and_security_flags(self):
        fn = self.function('validate_runtime')
        runtime = {
            'State': {'Running': True},
            'Config': {'User': '10001:10001', 'Env': ['ERP_DB_NAME=aibaba_erp', 'ERP_DB_USER=aibaba_erp', 'ERP_DB_HOST=127.0.0.1', 'ERP_DB_PORT=15432']},
            'HostConfig': {'NetworkMode': 'host', 'ReadonlyRootfs': True, 'RestartPolicy': {'Name': 'unless-stopped'},
                           'CapDrop': ['ALL'], 'SecurityOpt': ['no-new-privileges'], 'Tmpfs': {'/tmp': 'rw,noexec,nosuid,size=64m'}},
            'Mounts': [{'Type': 'bind', 'Destination': '/app', 'Source': '/opt/mrp/api', 'RW': False},
                       {'Type': 'bind', 'Destination': '/data', 'Source': '/opt/mrp/data', 'RW': True}],
        }
        fn(runtime)
        for section, field, bad in [('State', 'Running', False), ('Config', 'User', 'root'),
                                    ('Config', 'Env', ['ERP_DB_NAME=saiflow']),
                                    ('HostConfig', 'ReadonlyRootfs', False), ('HostConfig', 'CapDrop', []),
                                    ('HostConfig', 'SecurityOpt', []), ('HostConfig', 'NetworkMode', 'bridge')]:
            with self.subTest(field=field):
                changed = {**runtime, section: {**runtime[section], field: bad}}
                with self.assertRaises(RuntimeError):
                    fn(changed)

    def test_release_rejects_credential_and_non_chinese_build(self):
        fn = self.function('release_files')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'erp/frontend/dist').mkdir(parents=True)
            (root / 'erp/backend/app/modules/bom').mkdir(parents=True)
            (root / 'erp/backend/app/modules/plan').mkdir(parents=True)
            (root / 'erp/backend/app/modules/plan/manifest.py').write_text('plan', encoding='utf-8')
            (root / 'erp/backend/app/main.py').write_text('app', encoding='utf-8')
            (root / 'erp/backend/app/modules/bom/manifest.py').write_text('bom', encoding='utf-8')
            for module in ('mfg', 'route'):
                path = root / f'erp/backend/app/modules/{module}/manifest.py'
                path.parent.mkdir(parents=True)
                path.write_text(module, encoding='utf-8')
            index = root / 'erp/frontend/dist/index.html'
            index.write_text('<html lang="en">', encoding='utf-8')
            with self.assertRaises(RuntimeError):
                fn(root, ['synthetic-value'])
            index.write_text('<html lang="zh">synthetic-value', encoding='utf-8')
            with self.assertRaises(RuntimeError):
                fn(root, ['synthetic-value'])


if __name__ == '__main__':
    unittest.main()
