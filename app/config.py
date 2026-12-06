"""Settings, read from the environment and from `.env`."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://vet:vet@localhost:5455/vet"

    # Without a key the workflow is off: cards are saved with their facts only.
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    # Chosen by the evals and the benchmark of step 10 (plan/ai.md). The other
    # candidate is anthropic/claude-haiku-5.5.
    model: str = "openai/gpt-6-luna"
    judge_model: str = "anthropic/claude-sonnet-5.5"

    # A call waits for the model at most this long, when nothing is prepared for
    # its number. That is the exception: a prepared card reads a stored result.
    # Measured with the first workflow: the model answered within 900 ms in 28 of
    # 33 calls, within 1,200 ms in 32, and the longest call took 3.09 s (plan/ai.md).
    # A preparation may take longer.
    model_time_limit_ms: int = 2000
    prepare_time_limit_ms: int = 20_000

    # A clinic message that starts with one of these was not written by a person.
    # The data has no field for it (plan/card.md).
    automatic_openings: tuple[str, ...] = ("Reminder:", "Your invoice", "How was your recent visit")
    # A completed visit whose reason holds one of these words was a procedure (D41).
    procedure_words: tuple[str, ...] = ("surgery",)
    # An automatic clinic message that holds one of these asks the client to book.
    # A heuristic: the data has no field for what a reminder asks. "Is booked for"
    # must not match, so the list stays short and exact.
    booking_phrases: tuple[str, ...] = ("to book",)


@lru_cache
def get_settings() -> Settings:
    return Settings()
