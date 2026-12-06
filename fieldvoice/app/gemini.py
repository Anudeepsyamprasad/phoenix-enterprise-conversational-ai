"""One place that decides how we reach Gemini.

Default for the hackathon: Gemini Enterprise Agent Platform (formerly Vertex AI) on your own Google Cloud
project, billed to your credits, signed in with Google Cloud credentials (no API key).
Set in .env:
    GOOGLE_GENAI_USE_ENTERPRISE=true
    GOOGLE_CLOUD_PROJECT=your-project-id
    GOOGLE_CLOUD_LOCATION=asia-south1

Fallback for quick local tests only: GEMINI_API_KEY from AI Studio.
"""

import os

from google import genai


def use_platform() -> bool:
    return any(os.environ.get(k, "").lower() in ("true", "1")
               for k in ("GOOGLE_GENAI_USE_ENTERPRISE", "GOOGLE_GENAI_USE_VERTEXAI"))


def configured() -> str | None:
    """Return an error message if nothing is set up, else None."""
    if use_platform():
        if not os.environ.get("GOOGLE_CLOUD_PROJECT"):
            return "GOOGLE_CLOUD_PROJECT is missing in fieldvoice/.env"
        return None
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return None
    return "Not set up. Follow GCP_SETUP.md: set GOOGLE_GENAI_USE_ENTERPRISE=true and GOOGLE_CLOUD_PROJECT in fieldvoice/.env"


def describe() -> str:
    if use_platform():
        return (f"Gemini Enterprise Agent Platform · project {os.environ.get('GOOGLE_CLOUD_PROJECT')} · "
                f"{os.environ.get('GOOGLE_CLOUD_LOCATION', 'asia-south1')}")
    return "Gemini API key (AI Studio)"


_client = None


def client() -> genai.Client:
    global _client
    if _client is None:
        if use_platform():
            _client = genai.Client(vertexai=True, project=os.environ["GOOGLE_CLOUD_PROJECT"],
                                   location=os.environ.get("GOOGLE_CLOUD_LOCATION", "asia-south1"))
        else:
            _client = genai.Client()
    return _client
