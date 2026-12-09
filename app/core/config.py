from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("admin_user_ids")
    @classmethod
    def validate_admin_user_ids(cls, value: str) -> str:
        for admin_id in value.split(","):
            admin_id = admin_id.strip()
            if admin_id and (not admin_id.isdecimal() or int(admin_id) <= 0):
                raise ValueError("ADMIN_USER_IDS must be comma-separated positive Telegram user IDs")
        return value

    database_url: str
    redis_url: str
    bot_token: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout: float = 8.0
    openalex_api_key: str = ""
    wikidata_contact: str = ""
    debug: bool = False
    default_domain: str = "science"
    webhook_url: str = ""
    webhook_secret: str = ""
    enabled_domains: str = "science,history"

    free_daily_queries: int = 5
    premium_daily_queries: int = 200
    premium_price_stars: int = 100
    premium_days: int = 30
    support_contact: str = ""
    admin_user_ids: str = ""

    @property
    def admin_ids(self) -> frozenset[int]:
        return frozenset(
            int(admin_id.strip())
            for admin_id in self.admin_user_ids.split(",")
            if admin_id.strip()
        )


settings = Settings()
