from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    redis_url: str
    bot_token: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout: float = 30.0
    openalex_api_key: str = ""
    debug: bool = False
    default_domain: str = "science"
    webhook_url: str = ""
    webhook_secret: str = ""


settings = Settings()