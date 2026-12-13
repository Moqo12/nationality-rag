"""GOV.UK Content API client (https://www.gov.uk/api/content/{base_path}).

No API key is required, but GOV.UK's publishing team asks automated clients to identify
themselves with a descriptive User-Agent.

Two page shapes matter here (verified against live content API responses, not guessed):

- Single-body pages (document_type "answer", some "guidance"/"detailed_guide" pages):
  the body HTML lives at `details.body`.
- Multi-part guides (document_type "guide"): `details.parts` is a list of
  {"title": str, "slug": str, "body": str} - each part's title is promoted to an <h1> so
  chunking.header_hierarchy_chunk has a top-level breadcrumb per part.

Publication pages (document_type "guidance"/"publication" with file attachments, e.g.
Home Office caseworker guidance) carry their PDFs in `details.attachments`, each either
{"attachment_type": "html", ...} or {"attachment_type": "file", "url": ..., "content_type":
"application/pdf", ...} - only the latter is a PDF attachment.
"""

from __future__ import annotations

from dataclasses import dataclass

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from nationality_rag.config import settings

_CONTENT_API_BASE = "https://www.gov.uk/api/content"


@dataclass
class PdfAttachment:
    title: str
    url: str
    content_type: str | None


class GovukContentClient:
    def __init__(self) -> None:
        self._session = requests.Session()
        if settings.http_user_agent:
            self._session.headers["User-Agent"] = settings.http_user_agent

    @retry(
        reraise=True, stop=stop_after_attempt(5), wait=wait_exponential(multiplier=1, min=1, max=30)
    )
    def fetch_content(self, base_path: str) -> dict:
        path = base_path if base_path.startswith("/") else f"/{base_path}"
        response = self._session.get(f"{_CONTENT_API_BASE}{path}", timeout=30)
        response.raise_for_status()
        return response.json()

    def download_pdf(self, attachment: PdfAttachment, dest_path) -> None:
        response = self._session.get(attachment.url, timeout=60)
        response.raise_for_status()
        dest_path.write_bytes(response.content)


def extract_body_html(content: dict) -> str:
    """Single-body pages -> details.body as-is. Multi-part guides -> each part's body,
    with the part title promoted to an <h1> so the parts stay distinguishable after
    chunking (GOV.UK guides don't otherwise repeat the part title inside the body HTML).
    """
    details = content.get("details", {})
    if "parts" in details:
        pieces = []
        for part in details["parts"]:
            title = part.get("title", "")
            body = part.get("body", "")
            pieces.append(f"<h1>{title}</h1>\n{body}")
        return "\n\n".join(pieces)
    return details.get("body", "")


def extract_pdf_attachments(content: dict) -> list[PdfAttachment]:
    attachments = content.get("details", {}).get("attachments", [])
    return [
        PdfAttachment(
            title=a.get("title", ""),
            url=a["url"],
            content_type=a.get("content_type"),
        )
        for a in attachments
        if a.get("attachment_type") == "file" and a.get("content_type") == "application/pdf"
    ]


def content_version(content: dict) -> str | None:
    """public_updated_at is GOV.UK's own "when this was last substantively changed"
    field - more meaningful as a version marker than the record-level `updated_at`,
    which also ticks on purely technical republishes.
    """
    return content.get("public_updated_at")


def content_published_date(content: dict) -> str | None:
    return content.get("first_published_at")
