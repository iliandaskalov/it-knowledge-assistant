"""Central settings. Everything can be overridden with environment variables or .env."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

# Paths
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data" / "sanitized"))
CHROMA_DIR = Path(os.getenv("CHROMA_DIR", ROOT / "chroma_db"))
COLLECTION = os.getenv("CHROMA_COLLECTION", "it_incidents")

# Chunking
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "900"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "150"))
SECTIONS = [
    "Ticket Summary",
    "Findings",
    "Actions Completed",
    "Final State",
    "User Communication",
    "Operational Notes",
]
# A file needs at least this many named sections to be indexed.
MIN_SECTIONS = int(os.getenv("MIN_SECTIONS", "2"))
# A section holds fix steps if its name contains one of these (or starts with "Step 1", "Step 2"...).
# Retrieval always pulls fix sections in for the top matching docs.
FIX_MARKERS = ("actions completed", "actions taken", "resolution", "steps taken", "work performed",
               "fix", "solution", "remediation")

# Retrieval
TOP_K = int(os.getenv("TOP_K", "5"))
# Cosine similarity floor. Chunks below it are dropped; if none pass, the answer is "not found".
MIN_SIMILARITY = float(os.getenv("MIN_SIMILARITY", "0.30"))

# Generation
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
MAX_TOKENS = int(os.getenv("MAX_TOKENS", "2048"))
