from nationality_rag.ingestion.caseworker_pdf import page_chunks


def test_page_chunks_skips_blank_pages_but_keeps_page_numbers():
    pages = ["Page one text", "", "Page three text"]
    chunks = page_chunks("pdf:doc-1", pages)
    assert len(chunks) == 2
    assert chunks[0]["section_path"] == "Page 1 of 3"
    assert chunks[0]["chunk_id"] == "pdf:doc-1:page:0000"
    assert chunks[1]["section_path"] == "Page 3 of 3"
    assert chunks[1]["chunk_id"] == "pdf:doc-1:page:0001"  # order_index is dense, not page-indexed
