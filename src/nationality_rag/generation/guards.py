"""Input checks that run before any model call. Plain Python, no LangGraph."""

from __future__ import annotations

import re

_REMOVED = "[removed]"

# Identifiers people may paste in while describing their own case. They are never needed to
# answer a question about the law, and free-tier model input can be used by the provider.
_PERSONAL_DETAILS = [
    re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),  # email address
    re.compile(r"(?:\+44\s?|\b0)(?:\d[\s-]?){9,10}\b"),  # UK phone number
    re.compile(r"\b[A-Z]{2}\s?\d{2}\s?\d{2}\s?\d{2}\s?[A-D]\b", re.IGNORECASE),  # NI number
    re.compile(r"\b[A-Z]{0,3}\d{6,9}\b", re.IGNORECASE),  # passport, BRP or Home Office reference
    re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b", re.IGNORECASE),  # UK postcode
]

REDACTION_NOTICE = (
    "Some personal details (such as a reference number, email or phone number) were removed "
    "before your question was processed. You don't need them to ask about the rules."
)

ADVISER_NOTICE = (
    "This explains the general rules, not your own case. For advice on your situation, speak to "
    "a regulated immigration adviser or a solicitor."
)

_FIRST_PERSON = re.compile(r"\b(i|i'm|im|i've|ive|i'd|my|me|we|we're|our)\b", re.IGNORECASE)


def redact_personal_details(question: str) -> tuple[str, bool]:
    """Return the question with personal identifiers removed, and whether any were found."""
    redacted = question
    for pattern in _PERSONAL_DETAILS:
        redacted = pattern.sub(_REMOVED, redacted)
    return redacted, redacted != question


def is_about_own_case(question: str) -> bool:
    """True when the question is written about the asker's own situation."""
    return bool(_FIRST_PERSON.search(question))
