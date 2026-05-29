import os
import logging
from google import generativeai as genai
from google.generativeai.types import RequestOptions
from dotenv import load_dotenv

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

logger = logging.getLogger("jarvis.llm")

# Initialize Gemini SDK if key is available
if GEMINI_API_KEY and GEMINI_API_KEY != "YOUR_GEMINI_API_KEY_HERE":
    genai.configure(api_key=GEMINI_API_KEY)
    logger.info("Gemini API initialized successfully.")
else:
    logger.warning("Gemini API Key is missing or default placeholder. Jarvis will run in failover local mode.")

# Token count tracking variables for observability
token_metrics = {
    "input_tokens": 0,
    "output_tokens": 0,
    "estimated_cost_inr": 0.0
}

async def get_embedding(text: str) -> list[float]:
    """
    Calls the Gemini Embedding API (text-embedding-004) to generate
    a 768-dimensional vector. Falls back to a zero-vector on failure.
    """
    if not GEMINI_API_KEY or GEMINI_API_KEY == "YOUR_GEMINI_API_KEY_HERE":
        return [0.0] * 768
    
    try:
        response = genai.embed_content(
            model="models/gemini-embedding-001",
            content=text,
            task_type="retrieval_document"
        )
        vector = response["embedding"]
        return vector
    except Exception as e:
        logger.error(f"Failed to generate embedding: {str(e)}")
        return [0.0] * 768

def track_tokens(input_tokens: int, output_tokens: int):
    """
    Tracks token consumption and calculates estimated cost in INR.
    Gemini 1.5 Flash cost:
    - Input: $0.075 / 1M tokens -> ~0.0062 INR per 1K
    - Output: $0.30 / 1M tokens -> ~0.025 INR per 1K
    """
    global token_metrics
    token_metrics["input_tokens"] += input_tokens
    token_metrics["output_tokens"] += output_tokens
    
    # Simple conversion rate calculation (1 USD = 83 INR)
    cost_usd = ((input_tokens / 1_000_000) * 0.075) + ((output_tokens / 1_000_000) * 0.30)
    token_metrics["estimated_cost_inr"] += cost_usd * 83.0

def get_token_diagnostics() -> dict:
    """
    Returns the accumulated token metrics.
    """
    return token_metrics
