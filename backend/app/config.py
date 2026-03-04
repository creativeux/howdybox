from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql://howdybox:howdybox@localhost:5432/howdybox"
    voipms_username: str = ""
    voipms_password: str = ""

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
