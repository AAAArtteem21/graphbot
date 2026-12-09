from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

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


settings = Settings()
