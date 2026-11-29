from nationality_rag.ingestion.legislation import parse_legislation_xml

# Trimmed down to the structural elements actually verified against the live
# legislation.gov.uk XML for the British Nationality Act 1981 - see legislation.py's
# module docstring for what was checked against the real document.
_SAMPLE_XML = b"""<?xml version="1.0"?>
<Legislation xmlns="http://www.legislation.gov.uk/namespaces/legislation"
             xmlns:ukm="http://www.legislation.gov.uk/namespaces/metadata"
             xmlns:dc="http://purl.org/dc/elements/1.1/"
             DocumentURI="http://www.legislation.gov.uk/ukpga/1981/61"
             RestrictStartDate="2025-12-02">
  <ukm:PrimaryMetadata>
    <ukm:Metadata>
      <dc:title>British Nationality Act 1981</dc:title>
      <dc:date>1982-01-01</dc:date>
    </ukm:Metadata>
  </ukm:PrimaryMetadata>
  <Body>
    <P1group>
      <Title>Acquisition by birth or adoption</Title>
      <P1 id="section-1">
        <Pnumber>1</Pnumber>
        <P1para>
          <Text>A person born in the United Kingdom after commencement shall be a British citizen if at the time of the birth his father or mother is</Text>
          <P2 id="section-1-1">
            <Pnumber>a</Pnumber>
            <P2para><Text>a British citizen; or</Text></P2para>
          </P2>
        </P1para>
      </P1>
    </P1group>
    <P1group>
      <Title>Deprivation of citizenship</Title>
      <P1 id="section-40">
        <Pnumber>40</Pnumber>
        <P1para><Text>The Secretary of State may by order deprive a person of citizenship.</Text></P1para>
      </P1>
    </P1group>
  </Body>
</Legislation>
"""


def test_parse_legislation_xml_metadata():
    metadata, _sections = parse_legislation_xml(_SAMPLE_XML)
    assert metadata.title == "British Nationality Act 1981"
    assert metadata.source_url == "http://www.legislation.gov.uk/ukpga/1981/61"
    assert metadata.version == "2025-12-02"
    assert metadata.published_date == "1982-01-01"


def test_parse_legislation_xml_sections():
    _metadata, sections = parse_legislation_xml(_SAMPLE_XML)
    assert len(sections) == 2

    first = sections[0]
    assert first.section_id == "section-1"
    assert first.number == "1"
    assert first.title == "Acquisition by birth or adoption"
    assert "British citizen" in first.text

    second = sections[1]
    assert second.section_id == "section-40"
    assert second.number == "40"
    assert second.title == "Deprivation of citizenship"
    assert "deprive a person of citizenship" in second.text
