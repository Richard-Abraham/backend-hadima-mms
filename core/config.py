from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    APP_NAME: str = "HADIMA Africa MMS"
    APP_ENV: str = "production"
    APP_DEBUG: bool = False
    APP_URL: str = "http://localhost:8000"

    DATABASE_URL: str = "sqlite:///./hadima_mms.db"

    JWT_SECRET_KEY: str = "change-this-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRY_HOURS: int = 24

    CORS_ORIGINS: str = "http://localhost:5173"

    SASA_API_URL: str = "https://sasasignal.com/api/v1"
    SASA_EMAIL: Optional[str] = None
    SASA_PASSWORD: Optional[str] = None
    SASA_SENDER_ID: str = "HADIMA"

    MAIL_HOST: str = "smtp-relay.brevo.com"
    MAIL_PORT: int = 587
    MAIL_USERNAME: Optional[str] = None
    MAIL_PASSWORD: Optional[str] = None
    MAIL_FROM_ADDRESS: str = "hadimacbo@gmail.com"
    MAIL_FROM_NAME: str = "HADIMA Africa MMS"

    CRON_TOKEN: Optional[str] = None

    STORAGE_PATH: str = "./storage"

    class Config:
        env_file = ".env"
