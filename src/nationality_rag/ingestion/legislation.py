"""legislation.gov.uk XML client + parser (https://www.legislation.gov.uk/{type}/{year}/{number}/data.xml).

No API key required. Verified against the live British Nationality Act 1981 document
(https://www.legislation.gov.uk/ukpga/1981/61/data.xml), not guessed:

- Root <Legislation> carries `DocumentURI` (the canonical source URL) and
  `RestrictStartDate` - the as-of date for the text as fetched (legislation.gov.uk always
  serves the current revised text unless a dated URL is requested), used here as `version`.
- <ukm:Metadata><dc:title>, <dc:date> (enactment-era publication date, used as
  `published_date`) live under a namespaced metadata block.
- Each section is a <P1 id="section-N"> inside a <P1group>; subsections nest as
  <P2>/<P3>/<P4>, each with a <Pnumber> and a *para element wrapping <Text>. Amended text
  is wrapped in <Addition> tags, which `.itertext()` walks through transparently - no
  special unwrapping needed to get the plain text out.
"""

from __future__ import annotations

from dataclasses import dataclass

import requests
from lxml import etree
from tenacity import retry, stop_after_attempt, wait_exponential

from nationality_rag.config import settings

_LEG_NS = "http://www.legislation.gov.uk/namespaces/legislation"
_UKM_NS = "http://www.legislation.gov.uk/namespaces/metadata"
_DC_NS = "http://purl.org/dc/elements/1.1/"


def _tag(ns: str, name: str) -> str:
    return f"{{{ns}}}{name}"


@dataclass
class ActMetadata:
    title: str
    source_url: str
    version: str | None  # RestrictStartDate - the as-of date for this text
    published_date: str | None  # dc:date


@dataclass
class ActSection:
    section_id: str  # e.g. "section-4F", matches the <P1 id="..."> attribute
    number: str  # e.g. "4F"
    title: str | None  # the enclosing <P1group>'s <Title>, if any
    text: str


class LegislationClient:
    def __init__(self) -> None:
        self._session = requests.Session()
        if settings.http_user_agent:
            self._session.headers["User-Agent"] = settings.http_user_agent

    @retry(reraise=True, stop=stop_after_attempt(5), wait=wait_exponential(multiplier=1, min=1, max=30))
    def fetch_xml(self, leg_type: str, year: int, number: int) -> bytes:
        url = f"https://www.legislation.gov.uk/{leg_type}/{year}/{number}/data.xml"
        response = self._session.get(url, timeout=30)
        response.raise_for_status()
        return response.content


def parse_legislation_xml(xml_bytes: bytes) -> tuple[ActMetadata, list[ActSection]]:
    root = etree.fromstring(xml_bytes)

    metadata_el = root.find(f".//{_tag(_UKM_NS, 'Metadata')}")
    title = (metadata_el.findtext(_tag(_DC_NS, "title")) or "").strip() if metadata_el is not None else ""
    published_date = metadata_el.findtext(_tag(_DC_NS, "date")) if metadata_el is not None else None

    metadata = ActMetadata(
        title=title,
        source_url=root.get("DocumentURI") or "",
        version=root.get("RestrictStartDate"),
        published_date=published_date,
    )

    sections: list[ActSection] = []
    for group in root.iter(_tag(_LEG_NS, "P1group")):
        title_el = group.find(_tag(_LEG_NS, "Title"))
        group_title = "".join(title_el.itertext()).strip() if title_el is not None else None
        for p1 in group.findall(_tag(_LEG_NS, "P1")):
            section_id = p1.get("id")
            if section_id is None:
                # A handful of <P1> elements in the live document (verified against
                # section 2) carry no `id` at all - duplicates of a real, id-bearing
                # section rather than a distinct provision. Fabricating a fallback id
                # from the section number collided with the real section's id (two rows
                # for the same chunk_id); skipping these id-less duplicates instead of
                # guessing at why they're there keeps the data honest.
                continue
            number_el = p1.find(_tag(_LEG_NS, "Pnumber"))
            number = "".join(number_el.itertext()).strip() if number_el is not None else ""
            text = "".join(p1.itertext()).strip()
            sections.append(
                ActSection(section_id=section_id, number=number, title=group_title, text=text)
            )
    return metadata, sections
