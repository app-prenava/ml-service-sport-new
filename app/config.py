from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "prenava-ml-service"
    app_version: str = "1.0.0"
    model_path: str = "artifacts/model.joblib"
    metadata_path: str = "artifacts/metadata.json"
    rules_path: str = "configs/rules.yml"

    class Config:
        env_file = ".env"


settings = Settings()