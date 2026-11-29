from nationality_rag.ingestion.html_to_markdown import html_to_markdown


def test_heading_levels():
    html = "<html><body><h1>Title</h1><h2>Sub</h2><p>Text</p></body></html>"
    md = html_to_markdown(html)
    assert "# Title" in md
    assert "## Sub" in md
    assert "Text" in md


def test_table_with_rowspan_and_colspan_is_flattened():
    html = """
    <table>
      <tr><th colspan="2">Name</th><th>Value</th></tr>
      <tr><td rowspan="2">Alice</td><td>2024</td><td>100</td></tr>
      <tr><td>2025</td><td>200</td></tr>
    </table>
    """
    md = html_to_markdown(f"<html><body>{html}</body></html>")
    lines = [line for line in md.splitlines() if line.startswith("|")]
    assert len(lines) == 4  # header + separator + 2 data rows
    assert "Alice" in lines[2]
    assert "Alice" in lines[3]  # rowspan repeated onto the second row
    assert "100" in lines[2]
    assert "200" in lines[3]


def test_hidden_display_none_block_is_stripped():
    html = """
    <html><body>
      <div style="display: none">
        <span>Hidden tracking markup, not real content</span>
      </div>
      <p>Real guidance text</p>
    </body></html>
    """
    md = html_to_markdown(html)
    assert "Hidden tracking markup" not in md
    assert "Real guidance text" in md


def test_bold_oversized_paragraph_is_promoted_to_heading():
    html = """
    <html><body>
      <p><span style="font: 10pt Arial"><b>Not a heading, just a bold sentence that is also body-sized.</b></span></p>
      <p><span style="font: 16pt Arial"><b>Eligibility</b></span></p>
      <p><span style="font: 10pt Arial">Some regular body text follows.</span></p>
      <p><span style="font: 14pt Arial"><b>Good character requirement</b></span></p>
    </body></html>
    """
    md = html_to_markdown(html)
    assert "# Eligibility" in md
    assert "## Good character requirement" in md
    assert "Not a heading" in md and "# Not a heading" not in md


def test_list_items():
    html = "<html><body><ul><li>One</li><li>Two</li></ul></body></html>"
    md = html_to_markdown(html)
    assert "- One" in md
    assert "- Two" in md
