"""Runtime configuration, read from environment variables (prefix ``CLAIMS_``)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CLAIMS_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://claims:claims@localhost:5432/claims"
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "claims-dev-password"
    data_dir: str = "data"
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
