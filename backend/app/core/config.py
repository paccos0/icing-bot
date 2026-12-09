from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import AliasChoices, Field
from typing import List
import os

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "IcingBot"
    env: str = "development"
    host: str = Field(default="127.0.0.1", validation_alias=AliasChoices("ICINGBOT_HOST", "HOST"))
    port: int = Field(default=8000, validation_alias=AliasChoices("ICINGBOT_PORT", "PORT"))
    db_path: str = Field(
        default=os.path.abspath(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), 'data', 'icingbot.db')),
        validation_alias=AliasChoices("ICINGBOT_DB_PATH", "DB_PATH"),
    )
    api_token: str = Field(default="dev-local-token-change-me", validation_alias=AliasChoices("ICINGBOT_API_TOKEN", "API_TOKEN"))
    ea_token: str = Field(default="ea-local-token-change-me", validation_alias=AliasChoices("ICINGBOT_EA_TOKEN", "EA_TOKEN"))
    cors_origins: str = Field(default="http://127.0.0.1:5173,http://localhost:5173", validation_alias=AliasChoices("ICINGBOT_CORS_ORIGINS", "CORS_ORIGINS"))
    log_level: str = Field(default="INFO", validation_alias=AliasChoices("ICINGBOT_LOG_LEVEL", "LOG_LEVEL"))

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def resolved_db_path(self) -> str:
        p = self.db_path
        if not os.path.isabs(p):
            # resolve relative to current working directory (project root when launched normally)
            p = os.path.abspath(p)
        return p

settings = Settings()
