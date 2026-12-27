"""Keep tests isolated even if a real .env exists."""
import os
import tempfile
from pathlib import Path
import pytest

sandbox = tempfile.TemporaryDirectory()
os.environ.update(
    DATABASE_URL="sqlite:///" + (Path(sandbox.name)/"tests.db").as_posix(),
    LLM_PROVIDER="gemini",
    GROQ_API_KEY="", GROQ_FALLBACK="false", GEMINI_API_KEY="", GOOGLE_API_KEY="", APP_ENV="test",
    WEATHER_API_BASE_URL="http://127.0.0.1:1",
)

# The suite uses localhost only. Do not send test traffic through system proxies.
for key in ("ALL_PROXY","all_proxy","HTTP_PROXY","http_proxy","HTTPS_PROXY","https_proxy"):
    os.environ.pop(key,None)


@pytest.fixture(autouse=True)
def _reset_llm_provider_state():
    from genie_agent.provider_manager import reset_provider_state

    reset_provider_state()
    yield
    reset_provider_state()


def pytest_sessionfinish(session, exitstatus):
    from backend.app.database.session import engine
    engine.dispose()
