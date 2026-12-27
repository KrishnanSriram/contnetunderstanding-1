"""One call to Content Understanding, plus the time it took. Every part of the series uses this file."""
import json
import os
import time
from pathlib import Path

from azure.ai.contentunderstanding import ContentUnderstandingClient
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv

load_dotenv()


def make_client():
    return ContentUnderstandingClient(os.environ["CU_ENDPOINT"], DefaultAzureCredential())


def analyze(client, analyzer, path, pages=None):
    """Send one file (or a page range of it), wait, and return the result."""
    start = time.perf_counter()
    poller = client.begin_analyze_binary(
        analyzer, Path(path).read_bytes(), content_range=pages,
        processing_location=os.getenv("PROCESSING_LOCATION"))
    result = poller.result().as_dict()
    return {
        "file": Path(path).name,
        "analyzer": analyzer,
        "seconds": round(time.perf_counter() - start, 1),
        "warnings": result.get("warnings") or [],
        "content": result["contents"][0],
    }


def save(record, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=1, ensure_ascii=False))
