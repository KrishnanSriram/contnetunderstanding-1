"""Part 4: run guardrails over results that earlier parts already saved.

    python src/part4_guardrails.py out/part1 out/part2 out/part3/invoice out/part3/agreement
"""
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import requests
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from dotenv import load_dotenv
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

load_dotenv()
token = get_bearer_token_provider(DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default")
session = requests.Session()
session.mount("https://", HTTPAdapter(max_retries=Retry(
    total=6, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504), allowed_methods=None)))

# What to mask. Without this list the service also masks company names, dates and quantities.
PERSONAL = ["Person", "PhoneNumber", "Email", "Address", "CreditCardNumber", "InternationalBankingAccountNumber",
            "USBankAccountNumber", "USSocialSecurityNumber", "USUKPassportNumber"]


def post(path, body):
    """Call a guardrail. An error stops the run: a check that did not happen is not a pass."""
    r = session.post(os.environ["SAFETY_ENDPOINT"] + path, json=body, timeout=60,
                     headers={"Authorization": f"Bearer {token()}"})
    if not r.ok:
        raise SystemExit(f"{path} failed: {r.status_code} {r.text[:300]}")
    return r.json()


def pieces(text, size, overlap=0):
    """Cut text at a space or line break. The overlap keeps an attack from hiding on a cut."""
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            cut = max(text.rfind(" ", start, end), text.rfind("\n", start, end))
            end = cut + 1 if cut > start + overlap else end
        if text[start:end].strip():
            yield text[start:end]
        if end == len(text):
            return
        start = end - overlap


def has_injection(text):
    r = post("/contentsafety/text:shieldPrompt?api-version=2024-09-01",
             {"userPrompt": "Read this document.", "documents": [text]})
    return any(d["attackDetected"] for d in r["documentsAnalysis"])


def harms(text):
    r = post("/contentsafety/text:analyze?api-version=2024-09-01",
             {"text": text, "outputType": "FourSeverityLevels"})
    return {c["category"]: c["severity"] for c in r["categoriesAnalysis"] if c.get("severity")}


def redact(text):
    r = post("/language/:analyze-text?api-version=2023-04-01",
             {"kind": "PiiEntityRecognition", "parameters": {"modelVersion": "latest", "piiCategories": PERSONAL},
              "analysisInput": {"documents": [{"id": "1", "language": "en", "text": text}]}})["results"]
    if r.get("errors"):
        raise SystemExit(f"PII check failed: {r['errors']}")
    doc = r["documents"][0]
    return doc["redactedText"], Counter(e["category"] for e in doc["entities"])


def check(record):
    """Return the decision, the reasons and the redacted text for one saved result."""
    text = record["content"]["markdown"]
    # Part 3 results also have field values, and some of those were written by a model. Check them too.
    values = json.dumps(record["values"], ensure_ascii=False) if record.get("values") else ""
    block, review = [], []
    for piece in [*pieces(text, 10_000, 500), *pieces(values, 10_000, 500)]:
        if has_injection(piece):
            block.append("prompt injection")
        for category, severity in harms(piece).items():
            (block if severity >= 4 else review).append(f"{category} severity {severity}")
    if not text.strip():
        review.append("no text found")
    review += [f"low confidence: {name}" for name in record.get("review", [])]
    review += [f"service warning: {w.get('code')}" for w in record.get("warnings", [])]

    redacted, pii = [], Counter()
    for piece in pieces(text, 5_000):
        clean, found = redact(piece)
        redacted.append(clean)
        pii += found
    decision = "BLOCK" if block else "REVIEW" if review else "PASS"
    return decision, sorted(set(block + review)), dict(pii), "".join(redacted)


def main():
    """Check every saved result in the folders given on the command line."""
    folders = [Path(a) for a in sys.argv[1:]]
    files = [f for folder in folders for f in sorted(folder.glob("*.json"))]
    if not files:
        raise SystemExit("No saved results found. Run Parts 1 to 3 first, then pass their folders.")

    start, tally = time.perf_counter(), Counter()
    for f in files:
        record = json.loads(f.read_text())
        decision, reasons, pii, redacted = check(record)
        tally[decision] += 1
        out = Path("out/part4") / f.relative_to("out").with_suffix("")
        out.parent.mkdir(parents=True, exist_ok=True)
        Path(f"{out}.json").write_text(json.dumps(
            {"file": record["file"], "decision": decision, "reasons": reasons, "personal_data": pii}, indent=1))
        Path(f"{out}.redacted.md").write_text(redacted)
        masked = ", ".join(f"{kind} {n}" for kind, n in sorted(pii.items())) or "nothing"
        print(f"{decision:6} {f.stem}  masked: {masked}")
        for reason in reasons:
            print(f"         {reason}")

    print("-" * 60)
    print("Decisions:", dict(tally))
    print("Time     :", round(time.perf_counter() - start, 1), "seconds")


if __name__ == "__main__":
    main()