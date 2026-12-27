from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    SECRET_KEY: str = ""  # required, 32+ characters
    MASTER_ADMIN_PASSWORD: str = ""  # required to create the first admin
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    DATABASE_URL: str = ""
    SQLITE_URL: str = "sqlite:///./master_users.db"

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()

MIN_PASSWORD_LENGTH = 12


def check_required_settings(values: Settings) -> None:
    key = values.SECRET_KEY
    if len(key) < 32 or key == "master-portal-change-me-in-production":
        raise RuntimeError("SECRET_KEY must be set to a random value of 32+ characters")
