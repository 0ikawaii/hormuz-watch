import os
import time
from functools import lru_cache

from dotenv import load_dotenv
from loguru import logger

load_dotenv()

SECRETS_LOOKUP_DETAIL = "GEMINI_API_KEY found via os.getenv() / .env"

if not os.getenv("GEMINI_API_KEY"):
    try:
        import streamlit as st
        if "GEMINI_API_KEY" in st.secrets:
            os.environ["GEMINI_API_KEY"] = st.secrets["GEMINI_API_KEY"]
            SECRETS_LOOKUP_DETAIL = "GEMINI_API_KEY found via st.secrets"
        else:
            SECRETS_LOOKUP_DETAIL = (
                f"st.secrets loaded but has no GEMINI_API_KEY key "
                f"(keys present: {list(st.secrets.keys())})"
            )
    except Exception as e:
        SECRETS_LOOKUP_DETAIL = f"st.secrets access failed: {type(e).__name__}: {e}"
    logger.warning(f"[LLM] {SECRETS_LOOKUP_DETAIL}")

EMBEDDING_MODEL = "gemini-embedding-001"
GENERATION_MODEL = "gemini-flash-lite-latest"

RATE_LIMIT_MAX_RETRIES = 3
RATE_LIMIT_BACKOFF_SECONDS = 20


@lru_cache(maxsize=1)
def is_configured() -> bool:
    return bool(os.getenv("GEMINI_API_KEY"))


@lru_cache(maxsize=1)
def _client():
    from google import genai
    return genai.Client(api_key=os.getenv("GEMINI_API_KEY"))


def _is_rate_limit_error(e: Exception) -> bool:
    return "RESOURCE_EXHAUSTED" in str(e) or "429" in str(e)


def _is_daily_quota_error(e: Exception) -> bool:
    return "PerDay" in str(e)


def embed_text(text: str, task_type: str = "RETRIEVAL_DOCUMENT") -> list:
    if not is_configured():
        return None

    client = _client()
    for attempt in range(RATE_LIMIT_MAX_RETRIES + 1):
        try:
            result = client.models.embed_content(
                model=EMBEDDING_MODEL,
                contents=text,
                config={"task_type": task_type},
            )
            return result.embeddings[0].values
        except Exception as e:
            if _is_rate_limit_error(e) and not _is_daily_quota_error(e) and attempt < RATE_LIMIT_MAX_RETRIES:
                delay = RATE_LIMIT_BACKOFF_SECONDS * (attempt + 1)
                logger.info(f"[LLM] Embedding rate-limited, retrying in {delay}s "
                            f"({attempt + 1}/{RATE_LIMIT_MAX_RETRIES})...")
                time.sleep(delay)
                continue
            if _is_daily_quota_error(e):
                logger.warning(f"[LLM] Embedding model's daily free-tier quota is exhausted — "
                               f"not retrying (won't recover until quota resets): {e}")
            else:
                logger.warning(f"[LLM] Embedding failed (non-fatal): {e}")
            return None


def generate(prompt: str, response_schema: dict = None, temperature: float = 0.2) -> str:
    if not is_configured():
        return None

    client = _client()
    config = {"temperature": temperature}
    if response_schema:
        config["response_mime_type"] = "application/json"
        config["response_schema"] = response_schema

    for attempt in range(RATE_LIMIT_MAX_RETRIES + 1):
        try:
            response = client.models.generate_content(
                model=GENERATION_MODEL,
                contents=prompt,
                config=config,
            )
            return response.text
        except Exception as e:
            if _is_rate_limit_error(e) and not _is_daily_quota_error(e) and attempt < RATE_LIMIT_MAX_RETRIES:
                delay = RATE_LIMIT_BACKOFF_SECONDS * (attempt + 1)
                logger.info(f"[LLM] Generation rate-limited, retrying in {delay}s "
                            f"({attempt + 1}/{RATE_LIMIT_MAX_RETRIES})...")
                time.sleep(delay)
                continue
            if _is_daily_quota_error(e):
                logger.warning(f"[LLM] Generation model's daily free-tier quota is exhausted — "
                               f"not retrying (won't recover until quota resets): {e}")
            else:
                logger.warning(f"[LLM] Generation failed (non-fatal): {e}")
            return None
