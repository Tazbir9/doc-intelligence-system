from pydantic_settings import BaseSettings
from typing import List


class Settings(BaseSettings):
    DATABASE_URL: str = "sqlite:///./docintel.db"
    REDIS_URL: str = "redis://localhost:6379/0"
    USE_CELERY: bool = False

    LLM_PROVIDER: str = "fallback"  # openai | fallback
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    OPENAI_EMBEDDING_MODEL: str = "text-embedding-3-small"

    UPLOAD_DIR: str = "./uploads"
    MAX_FILE_SIZE_MB: int = 200
    PDF_PAGE_BATCH_SIZE: int = 25
    AMOUNT_TOLERANCE: float = 0.02

    API_KEY: str = ""
    CORS_ORIGINS: str = "http://localhost:3000"

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
