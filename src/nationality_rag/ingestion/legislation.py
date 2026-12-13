"""legislation.gov.uk XML client + parser (https://www.legislation.gov.uk/{type}/{year}/{number}/data.xml).

No API key required. Verified against the live British Nationality Act 1981 document
(https://www.legislation.gov.uk/ukpga/1981/61/data.xml), not guessed:

- Root <Legislation> carries `DocumentURI` (the canonical source URL) and
  `RestrictStartDate` - the as-of date for the text as fetched (legislation.gov.uk always
  serves the current revised text unless a dated URL is requested), used here as `version`.
- <ukm:Metadata><dc:title>, <dc:date> (enactment-era publication date, used as
  `published_date`) live under a namespaced metadata block.
- Each body section and Schedule paragraph is a <P1 id="...">; subsections nest as
  <P2>/<P3>/<P4>, each with a <Pnumber> and a *para element wrapping <Text>. A <P1> may sit
  under <P1group>, <Pblock>, <Part> or <ScheduleBody>. Schedules 3, 6 and 9 have none.
- Amended text is wrapped in inline <Addition>/<Substitution> tags.
- <BlockAmendment> quotes text being inserted into other Acts, including <P1> elements.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import requests
from lxml import etree
from tenacity import retry, stop_after_attempt, wait_exponential

from nationality_rag.config import settings

_LEG_NS = "http://www.legislation.gov.uk/namespaces/legislation"
_UKM_NS = "http://www.legislation.gov.uk/namespaces/metadata"
_DC_NS = "http://purl.org/dc/elements/1.1/"


_LINE_TAGS = {"P", "P1", "P2", "P3", "P4", "P5", "P6", "P7", "Text", "ListItem", "tr", "Title"}
_JOIN_NEXT = "\x00"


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
    section_id: str  # the XML id, e.g. "section-4F" or "schedule-1-paragraph-2A"
    number: str  # section or paragraph number, e.g. "4F"; "" for a whole Schedule
    title: str | None  # the nearest heading above the provision
    text: str
    schedule: str | None = None  # Schedule number, e.g. "1"; None for a body section

    @property
    def citation(self) -> str:
        """How a reader would refer to it, e.g. "Schedule 1, paragraph 2: ..."."""
        if self.schedule is None:
            label = f"Section {self.number}"
        elif self.number:
            label = f"Schedule {self.schedule}, paragraph {self.number}"
        else:
            label = f"Schedule {self.schedule}"
        return f"{label}: {self.title}" if self.title else label


class LegislationClient:
    def __init__(self) -> None:
        self._session = requests.Session()
        if settings.http_user_agent:
            self._session.headers["User-Agent"] = settings.http_user_agent

    @retry(
        reraise=True, stop=stop_after_attempt(5), wait=wait_exponential(multiplier=1, min=1, max=30)
    )
    def fetch_xml(self, leg_type: str, year: int, number: int) -> bytes:
        url = f"https://www.legislation.gov.uk/{leg_type}/{year}/{number}/data.xml"
        response = self._session.get(url, timeout=30)
        response.raise_for_status()
        return response.content


def parse_legislation_xml(xml_bytes: bytes) -> tuple[ActMetadata, list[ActSection]]:
    root = etree.fromstring(xml_bytes)

    metadata_el = root.find(f".//{_tag(_UKM_NS, 'Metadata')}")
    title = (
        (metadata_el.findtext(_tag(_DC_NS, "title")) or "").strip()
        if metadata_el is not None
        else ""
    )
    published_date = metadata_el.findtext(_tag(_DC_NS, "date")) if metadata_el is not None else None

    metadata = ActMetadata(
        title=title,
        source_url=root.get("DocumentURI") or "",
        version=root.get("RestrictStartDate"),
        published_date=published_date,
    )

    return metadata, _provisions(root)


def _provisions(root) -> list[ActSection]:
    """Body sections and Schedule paragraphs, in document order.

    A <P1> can sit under <P1group>, <Pblock>, <Part> or <ScheduleBody>, so all of them are
    visited. A Schedule with no <P1> at all (a list of countries, a table of repeals) is
    kept whole.
    """
    sections: list[ActSection] = []
    for el in root.iter(_tag(_LEG_NS, "P1"), _tag(_LEG_NS, "Schedule")):
        # Text inside <BlockAmendment> is another Act being quoted, not a provision of this one.
        if any(a.tag == _tag(_LEG_NS, "BlockAmendment") for a in el.iterancestors()):
            continue
        if el.tag == _tag(_LEG_NS, "Schedule"):
            if el.find(f".//{_tag(_LEG_NS, 'P1')}") is None:
                sections.append(
                    ActSection(
                        section_id=el.get("id"),
                        number="",
                        title=_text_of(
                            el.find(f"{_tag(_LEG_NS, 'TitleBlock')}/{_tag(_LEG_NS, 'Title')}")
                        ),
                        text=_render(el.find(_tag(_LEG_NS, "ScheduleBody"))),
                        schedule=_schedule_number(el),
                    )
                )
            continue
        schedule = next(el.iterancestors(_tag(_LEG_NS, "Schedule")), None)
        sections.append(
            ActSection(
                section_id=el.get("id"),
                number=_text_of(el.find(_tag(_LEG_NS, "Pnumber"))) or "",
                title=_heading_above(el),
                text=_render(el),
                schedule=_schedule_number(schedule) if schedule is not None else None,
            )
        )
    return sections


def _text_of(el) -> str | None:
    return " ".join("".join(el.itertext()).split()) if el is not None else None


def _schedule_number(schedule) -> str:
    # <Number> reads "SCHEDULE 4A".
    return (_text_of(schedule.find(_tag(_LEG_NS, "Number"))) or "").split(" ")[-1]


def _heading_above(el) -> str | None:
    for ancestor in el.iterancestors():
        title = ancestor.find(_tag(_LEG_NS, "Title"))
        if title is None:
            title = ancestor.find(f"{_tag(_LEG_NS, 'TitleBlock')}/{_tag(_LEG_NS, 'Title')}")
        if title is not None:
            return _text_of(title)
    return None


def _render(element) -> str:
    """Plain text with one line per provision, list item or table row. Inline markup such as
    <Addition> is joined with no added space, so amended words are not split apart.
    """
    parts: list[str] = []

    def walk(node) -> None:
        if not isinstance(node.tag, str):  # XML comment or processing instruction
            return
        name = etree.QName(node).localname
        if name == "Pnumber":
            number = _text_of(node)
            is_top = etree.QName(node.getparent()).localname == "P1"
            parts.append(f"\n{number if is_top else f'({number})'} {_JOIN_NEXT}")
            return
        if name in _LINE_TAGS:
            parts.append("\n")
        parts.append(re.sub(r"\s+", " ", node.text or ""))
        for child in node:
            walk(child)
            parts.append(re.sub(r"\s+", " ", child.tail or ""))
        if name in ("td", "th"):
            parts.append(" ")

    if element is None:
        return ""
    walk(element)
    # A number stays on the same line as the text it introduces.
    text = re.sub(rf"{_JOIN_NEXT}\s*", "", "".join(parts))
    return "\n".join(line for raw in text.split("\n") if (line := " ".join(raw.split())))
