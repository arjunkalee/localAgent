"""Quick check that GEMINI_API_KEY in .env works."""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import errors

load_dotenv(Path(__file__).resolve().parent / ".env")

api_key = os.environ.get("GEMINI_API_KEY", "").strip()
if not api_key or api_key == "your_api_key_here":
    sys.exit("Set GEMINI_API_KEY in .env (copy from .env.example)")

client = genai.Client(api_key=api_key)
model = "gemini-2.5-flash"

try:
    response = client.models.generate_content(
        model=model,
        contents="Reply with exactly: OK",
    )
    print(f"Success ({model}):", response.text.strip())
except errors.ClientError as e:
    msg = str(e)
    if "API_KEY_INVALID" in msg or "API Key not found" in msg:
        sys.exit(
            "Invalid API key.\n"
            "  1. Create a key at https://aistudio.google.com/apikey\n"
            "  2. Paste it into .env (not .env.example)\n"
            "  3. Save the file and run this script again"
        )
    if "prepayment credits are depleted" in msg:
        sys.exit(
            "Billing: prepayment credits depleted for this project.\n"
            "  AI Studio may show Free tier, but this key's project still needs\n"
            "  credits or a new project. See https://ai.studio/projects"
        )
    if "RESOURCE_EXHAUSTED" in msg or "429" in msg:
        sys.exit(f"Quota/rate limit (429). Wait a minute or check https://ai.dev/rate-limit\n\n{msg}")
    raise
