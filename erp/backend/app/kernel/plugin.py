import importlib
import logging
from dataclasses import dataclass, field
from typing import Any, Callable

from sqlalchemy import Connection, select, text
from sqlalchemy.dialects.postgresql import insert

from .db import Base, engine, new_session

log = logging.getLogger('erp.plugin')
INSTALL_LOCK = 734_200_001


class PluginError(RuntimeError):
    pass


@dataclass
class PermissionDef:
    code: str
    name: dict[str, str]
    sensitive: bool = False


@dataclass
class AppDef:
    id: str
    group: str
    icon: str
    route: str
    name: dict[str, str]
    description: dict[str, str]
    permission: str


@dataclass
class ApprovalHandler:
    module: str
    name: dict[str, str]
    on_approved: Callable[[Any, int], None]
    on_rejected: Callable[[Any, int, str], None]
    route: str = ''
    amount_permission: str = ''


@dataclass
class Metric:
    key: str
    label: dict[str, str]
    value: Any
    unit: str
    source: str
    cutoff: str
    completeness: str = 'complete'
    drilldown: str | None = None
    note: dict[str, str] | None = None


@dataclass
class DashboardProvider:
    theme: str
    module: str
    permission: str
    collect: Callable[[Any], list[Metric]]


@dataclass
class Manifest:
    id: str
    version: str
    name: dict[str, str]
    description: dict[str, str]
    requires: dict[str, str] = field(default_factory=dict)
    required: bool = False
    contract_version: str = '1.0'
    permissions: list[PermissionDef] = field(default_factory=list)
    apps: list[AppDef] = field(default_factory=list)
    routers: list[Any] = field(default_factory=list)
    migrations: list[tuple[str, Callable[[Connection], None]]] = field(default_factory=list)
    event_consumers: dict[str, Callable[[Any, Any], None]] = field(default_factory=dict)
    approval_handlers: dict[str, ApprovalHandler] = field(default_factory=dict)
    dashboard_providers: list[DashboardProvider] = field(default_factory=list)
    attachment_owners: dict[str, Callable[[Any, int, bool], None]] = field(default_factory=dict)
    seed: Callable[[Any], None] | None = None


def _ver(value: str) -> tuple[int, ...]:
    return tuple(int(p) for p in value.split('.'))


def satisfies(version: str, spec: str) -> bool:
    for clause in filter(None, (c.strip() for c in spec.split(','))):
        for op in ('>=', '<=', '==', '>', '<'):
            if clause.startswith(op):
                target, actual = _ver(clause[len(op):]), _ver(version)
                width = max(len(target), len(actual))
                target, actual = target + (0,) * (width - len(target)), actual + (0,) * (width - len(actual))
                ok = {'>=': actual >= target, '<=': actual <= target, '==': actual == target, '>': actual > target, '<': actual < target}[op]
                if not ok:
                    return False
                break
        else:
            raise PluginError(f'Unsupported version clause {clause!r}')
    return True


def create_tables(prefix: str) -> Callable[[Connection], None]:
    def run(conn: Connection) -> None:
        tables = [t for name, t in Base.metadata.tables.items() if name.startswith(prefix)]
        Base.metadata.create_all(conn, tables=tables)
    return run


def grant_roles(grants: dict[str, list[str]]) -> Callable[[Connection], None]:
    def run(conn: Connection) -> None:
        from .models import Role
        for code, perms in grants.items():
            current = conn.execute(select(Role.permissions).where(Role.code == code, Role.is_system.is_(True))).scalar()
            if current is not None:
                conn.execute(Role.__table__.update().where(Role.code == code).values(permissions=sorted(set(current) | set(perms))))
    return run


class Registry:
    def __init__(self) -> None:
        self.modules: list[Manifest] = []
        self.consumers: dict[str, list[tuple[str, Callable]]] = {}
        self.approval_handlers: dict[str, ApprovalHandler] = {}
        self.providers: list[DashboardProvider] = []
        self.attachment_owners: dict[str, Callable] = {}
        self.permissions: dict[str, PermissionDef] = {}

    @property
    def ids(self) -> list[str]:
        return [m.id for m in self.modules]

    def get(self, module_id: str) -> Manifest | None:
        return next((m for m in self.modules if m.id == module_id), None)

    def load(self, ids: list[str]) -> 'Registry':
        if 'CORE' not in ids:
            ids = ['CORE', *ids]
        manifests = {}
        for module_id in dict.fromkeys(ids):
            try:
                mod = importlib.import_module(f'app.modules.{module_id.lower()}.manifest')
            except ModuleNotFoundError as exc:
                raise PluginError(f'Module {module_id} is not available: {exc}') from exc
            manifest: Manifest = mod.MANIFEST
            if manifest.id != module_id:
                raise PluginError(f'Manifest id {manifest.id} does not match {module_id}')
            manifests[module_id] = manifest
        for manifest in manifests.values():
            for dep, spec in manifest.requires.items():
                if dep not in manifests:
                    raise PluginError(f'{manifest.id} requires {dep} which is not enabled')
                if not satisfies(manifests[dep].version, spec):
                    raise PluginError(f'{manifest.id} requires {dep} {spec}, found {manifests[dep].version}')
        self.modules = self._order(manifests)
        for manifest in self.modules:
            for event_type, fn in manifest.event_consumers.items():
                self.consumers.setdefault(event_type, []).append((f'{manifest.id}.{fn.__name__}', fn))
            for doc_type, handler in manifest.approval_handlers.items():
                if doc_type in self.approval_handlers:
                    raise PluginError(f'Approval doc type {doc_type} registered twice')
                self.approval_handlers[doc_type] = handler
            self.providers.extend(manifest.dashboard_providers)
            self.attachment_owners.update(manifest.attachment_owners)
            for perm in manifest.permissions:
                self.permissions[perm.code] = perm
        return self

    @staticmethod
    def _order(manifests: dict[str, Manifest]) -> list[Manifest]:
        ordered, state = [], {}

        def visit(module_id: str, path: tuple[str, ...]) -> None:
            if state.get(module_id) == 'done':
                return
            if state.get(module_id) == 'visiting':
                raise PluginError('Dependency cycle: ' + ' -> '.join((*path, module_id)))
            state[module_id] = 'visiting'
            for dep in sorted(manifests[module_id].requires):
                visit(dep, (*path, module_id))
            state[module_id] = 'done'
            ordered.append(manifests[module_id])

        for module_id in manifests:
            visit(module_id, ())
        return ordered

    def install(self) -> None:
        from .models import Audit, Migration, Module, Role
        with engine().begin() as conn:
            conn.execute(text('SELECT pg_advisory_xact_lock(:k)'), {'k': INSTALL_LOCK})
            Base.metadata.create_all(conn, tables=[Module.__table__, Migration.__table__])
            installed = {row.id: row.version for row in conn.execute(select(Module.id, Module.version))}
            for manifest in self.modules:
                previous = installed.get(manifest.id)
                if previous and _ver(previous) > _ver(manifest.version):
                    raise PluginError(f'{manifest.id} {manifest.version} is older than installed {previous}; downgrade is not supported')
                applied = set(conn.execute(select(Migration.name).where(Migration.module == manifest.id)).scalars())
                for name, fn in manifest.migrations:
                    if name in applied:
                        continue
                    log.info('Applying %s.%s', manifest.id, name)
                    with conn.begin_nested():
                        fn(conn)
                        conn.execute(insert(Migration).values(module=manifest.id, name=name))
                conn.execute(insert(Module).values(id=manifest.id, version=manifest.version, state='installed')
                             .on_conflict_do_update(index_elements=['id'], set_={'version': manifest.version, 'state': 'installed', 'updated_at': text('now()')}))
            admin = conn.execute(select(Role.id, Role.permissions, Role.scope, Role.version).where(
                Role.code == 'sysadmin', Role.is_system.is_(True))).one()
            permissions = sorted(self.permissions)
            if admin.permissions != permissions or admin.scope != 'all':
                conn.execute(Role.__table__.update().where(Role.id == admin.id).values(
                    permissions=permissions, scope='all', version=admin.version + 1))
                conn.execute(insert(Audit).values(module='CORE', action='role.sync_sysadmin', category='authorization',
                    entity='core.role', entity_id=str(admin.id), summary='System administrator permissions synchronized with enabled plugins',
                    detail={'before': {'permissions': admin.permissions, 'scope': admin.scope},
                            'after': {'permissions': permissions, 'scope': 'all'}}))
        with new_session() as db:
            for manifest in self.modules:
                if manifest.seed:
                    manifest.seed(db)
            db.commit()


registry = Registry()
