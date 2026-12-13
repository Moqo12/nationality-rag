from nationality_rag.ingestion.chunking import fixed_length_chunk, header_hierarchy_chunk


def test_fixed_length_chunk_covers_whole_text_with_overlap():
    text = "x" * 2500
    chunks = fixed_length_chunk("doc-1", text, chunk_size=1000, overlap=100)
    assert chunks[0]["section_path"] is None
    assert chunks[0]["chunk_id"] == "doc-1:fixed_length:0000"
    # every char index should be covered by at least one chunk
    covered = set()
    pos = 0
    for c in chunks:
        covered.update(range(pos, pos + len(c["text"])))
        pos += len(c["text"])
    assert len(chunks) == 3  # 1000, 1000, 500-ish with 100 overlap


def test_header_hierarchy_chunk_tracks_breadcrumb():
    text = (
        "# Eligibility\n"
        "intro text\n"
        "## Good character requirement\n"
        "| Rule | Applies |\n| --- |\n| No unspent convictions | Yes |\n"
    )
    chunks = header_hierarchy_chunk("doc-1", text)
    paths = [c["section_path"] for c in chunks]
    assert "Eligibility" in paths
    assert "Eligibility > Good character requirement" in paths
    table_chunk = next(
        c for c in chunks if c["section_path"] and "Good character" in c["section_path"]
    )
    assert table_chunk["is_table"] is True


def test_header_hierarchy_chunk_splits_oversized_section():
    text = "# Big Section\n" + ("word " * 1000)
    chunks = header_hierarchy_chunk("doc-1", text, max_section_chars=500, overlap=50)
    assert len(chunks) > 1
    assert all(c["section_path"] == "Big Section" for c in chunks)


def test_oversized_section_is_not_cut_mid_word():
    words = [f"word{i}" for i in range(300)]
    chunks = header_hierarchy_chunk(
        "doc-1", "# Big\n" + " ".join(words), max_section_chars=200, overlap=40
    )
    assert all(len(c["text"]) <= 200 for c in chunks)
    assert {w for c in chunks for w in c["text"].split()} == set(words)
