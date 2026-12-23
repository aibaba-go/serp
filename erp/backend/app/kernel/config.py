from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_MODULES = ('CORE', 'MASTER', 'STOCK', 'PURCHASE', 'TRADE', 'SETTLE', 'ANALYTICS')
ROOT = Path(__file__).resolve().parents[2]
SECRETS = ROOT.parent / '.secrets' / 'db.env'


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix='ERP_', env_file=(str(SECRETS), str(ROOT / '.env')), extra='ignore')

    db_host: str = 'localhost'
    db_port: int = 5432
    db_user: str = 'aibaba_erp'
    db_password: str = ''
    db_name: str = 'aibaba_erp'
    modules: str = ','.join(BASE_MODULES)
    data_dir: Path = ROOT / 'data'
    session_hours: int = 12
    cookie_secure: bool = True
    bootstrap_admin_login: str = 'admin'
    bootstrap_admin_password: str | None = None
    run_dispatcher: bool = True
    dispatch_interval: float = 3.0
    max_upload_mb: int = 20
    login_max_failures: int = 5
    login_lock_minutes: int = 15
    business_timezone: str = 'Asia/Bangkok'

    @property
    def database_url(self) -> str:
        return f'postgresql+psycopg://{quote(self.db_user)}:{quote(self.db_password)}@{self.db_host}:{self.db_port}/{self.db_name}'

    @property
    def module_ids(self) -> list[str]:
        return [m.strip().upper() for m in self.modules.split(',') if m.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
