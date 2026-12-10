from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NANODESK_", env_file=".env", extra="ignore")

    telegram_bot_token: str = ""
    telegram_webhook_secret: str = ""
    backend_url: str = "http://localhost:8081"
    tenants_dir: str = "configs/tenants"
    default_tenant: str = "telco"
    # Until account linking exists (see roadmap), every chat maps to this demo customer.
    demo_customer_id: str = "c-1001"
    log_level: str = "INFO"
