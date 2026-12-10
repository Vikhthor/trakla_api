from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache
from enum import Enum

class DBType(str, Enum):
    sqlite = "sqlite"
    mysql = "mysql"
    postgres = "postgres"

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")
    db_host: str
    db_name: str
    db_user: str
    db_password: str
    db_type: DBType | None = "mysql"
    allow_cors: str
    smtp_host: str | None = None
    smtp_port: str | None = None
    smtp_user: str | None = None
    smtp_password: str | None = None
    mail_from: str | None = None
    app_url: str | None = None
    pdf_generator: str | None = None # "chrome", "wkhtmltopdf", "Typst"
    chromium_download_url: str | None = None
    chromium_version: str | None = None
    playwright_chromium_version: str | None = None
    chromium_download_base_url: str | None = None
    playwright_chromium_download_base_url: str | None = None
    chromium_websocket_url: str | None = None
    chromium_max_concurrent: int | None = 1
    use_persistent_chromium: bool | None = False
    chromium_start_timeout: int | None = 3
    developer_mode: bool | None = False

@lru_cache
def get_settings():
    """
    Get application settings
    """
    return Settings()

# @app.get("/info")
# async def info(settings: Annotated[Settings, Depends(get_settings)]):
#     return {
#         "app_name": settings.app_name,
#         "admin_email": settings.admin_email,
#         "items_per_user": settings.items_per_user,
#     }