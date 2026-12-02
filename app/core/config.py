from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    database_url: str
    redis_url: str
    bot_token: str = ""
    llm_api_key: str = ""
    openalex_api_key: str = ""
    debug: bool = False


settings = Settings()
