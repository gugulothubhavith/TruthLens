import os
import logging
from openai import OpenAI

logger = logging.getLogger("TruthLensAI.LLMUtils")

# Model configuration
DEFAULT_MODEL = "meta/llama-3.3-70b-instruct"
SMALL_MODEL = "meta/llama-3.1-8b-instruct"

def get_nvidia_client():
    """Returns an initialized OpenAI client for Nvidia NIM API if the key is present."""
    api_key = os.getenv("NVIDIA_API_KEY", "")
    if not api_key:
        return None
    try:
        return OpenAI(
            base_url="https://integrate.api.nvidia.com/v1",
            api_key=api_key,
            timeout=15.0,
            max_retries=2
        )
    except Exception as e:
        logger.error("Failed to initialize OpenAI client for Nvidia NIM: %s", e)
        return None
