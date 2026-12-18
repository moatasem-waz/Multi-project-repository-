from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "Arabic Live Translator"
    app_env: str = "development"
    database_url: str = "sqlite:///./translator.db"
    whisper_model: str = "small"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    source_language: str = "ar"
    target_language: str = "en"
    token_pepper: str = "development-only-change-me"
    max_audio_seconds_per_chunk: int = 18
    max_session_text_chars: int = 100000

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
