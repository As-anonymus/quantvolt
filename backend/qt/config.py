from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Config(BaseSettings):
    """Process configuration. Trading limits live in the database, not here."""
    model_config = SettingsConfigDict(env_prefix="QT_", env_file=ROOT / ".env", extra="ignore")

    data_dir: Path = ROOT / "data"
    database_url: str | None = None      # e.g. postgresql+psycopg://... ; default is local SQLite
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    session_hours: int = 12
    cookie_secure: bool = False          # set true when served over HTTPS
    demo: bool = False                   # invented data, no downloads, no broker keys
    background: bool = True              # quote poller and paper engine loop
    ollama_url: str = "http://localhost:11434"
    ai_timeout_seconds: float = 60

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{self.data_dir / 'quant.db'}"


config = Config()
config.data_dir.mkdir(parents=True, exist_ok=True)
