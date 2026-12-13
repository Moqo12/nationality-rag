from nationality_rag.ingestion.govuk_content import (
    content_published_date,
    content_version,
    extract_body_html,
    extract_pdf_attachments,
)


def test_extract_body_html_single_body_page():
    content = {"details": {"body": "<p>Check if you can become a British citizen.</p>"}}
    assert extract_body_html(content) == "<p>Check if you can become a British citizen.</p>"


def test_extract_body_html_multi_part_guide():
    content = {
        "details": {
            "parts": [
                {
                    "title": "Eligibility and fees",
                    "slug": "eligibility-and-fees",
                    "body": "<p>Who can apply.</p>",
                },
                {"title": "How to apply", "slug": "how-to-apply", "body": "<p>Apply online.</p>"},
            ]
        }
    }
    html = extract_body_html(content)
    assert "<h1>Eligibility and fees</h1>" in html
    assert "<p>Who can apply.</p>" in html
    assert "<h1>How to apply</h1>" in html
    assert "<p>Apply online.</p>" in html


def test_extract_pdf_attachments_filters_to_pdf_files():
    content = {
        "details": {
            "attachments": [
                {
                    "attachment_type": "html",
                    "title": "Automatic acquisition (accessible)",
                    "url": "/guidance/x",
                },
                {
                    "attachment_type": "file",
                    "title": "Automatic acquisition",
                    "url": "https://assets.publishing.service.gov.uk/media/abc/file.pdf",
                    "content_type": "application/pdf",
                },
            ]
        }
    }
    attachments = extract_pdf_attachments(content)
    assert len(attachments) == 1
    assert attachments[0].title == "Automatic acquisition"
    assert attachments[0].url.endswith("file.pdf")


def test_content_version_and_published_date():
    content = {
        "public_updated_at": "2023-11-21T12:43:17+00:00",
        "first_published_at": "2017-07-27T00:00:00+01:00",
        "updated_at": "2026-09-10T16:52:19+01:00",  # record-level, not used as version
    }
    assert content_version(content) == "2023-11-21T12:43:17+00:00"
    assert content_published_date(content) == "2017-07-27T00:00:00+01:00"
