from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "local"
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "openrouter/free"
    llm_fallback_models: str = ""
    llm_timeout_seconds: float = 30
    llm_max_retries: int = 2
    llm_retry_backoff_seconds: float = 0.25
    database_path: str = "data/agent_leads.sqlite3"
    database_url: str = ""
    frontend_origin: str = "http://localhost:8000"
    rate_limit_analyze_requests: int = 30
    rate_limit_window_seconds: int = 60
    crm_webhook_url: str = ""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
