from nationality_rag.ingestion.legislation import parse_legislation_xml

_XML = b"""<?xml version="1.0"?>
<Legislation xmlns="http://www.legislation.gov.uk/namespaces/legislation">
  <Body>
    <P1group><Title>Amendments</Title>
      <P1 id="section-39"><Pnumber>39</Pnumber><P1para>
        <Text>For the section substitute</Text>
        <BlockAmendment><P1group><P1><Pnumber>2</Pnumber>
          <P1para><Text>Quoted from another Act.</Text></P1para></P1></P1group></BlockAmendment>
      </P1para></P1>
    </P1group>
  </Body>
  <Schedules>
    <Schedule id="schedule-1"><Number>SCHEDULE 1</Number>
      <TitleBlock><Title>Requirements for Naturalisation</Title></TitleBlock>
      <ScheduleBody><Pblock><Title>Naturalisation under section 6(1)</Title>
        <P1 id="schedule-1-paragraph-1"><Pnumber>1</Pnumber><P1para>
          <P2><Pnumber>1</Pnumber><P2para><Text>The requirements are\xe2\x80\x94</Text>
            <P3><Pnumber>a</Pnumber><P3para><Text>good <Addition>char</Addition>acter; and</Text></P3para></P3>
          </P2para></P2>
        </P1para></P1>
      </Pblock></ScheduleBody>
    </Schedule>
    <Schedule id="schedule-3"><Number>SCHEDULE 3</Number>
      <TitleBlock><Title>Commonwealth Countries</Title></TitleBlock>
      <ScheduleBody><P><Text>Australia</Text></P><P><Text>Canada</Text></P></ScheduleBody>
    </Schedule>
  </Schedules>
</Legislation>
"""


def test_schedules_are_parsed_and_cited_as_schedules():
    _, sections = parse_legislation_xml(_XML)
    assert [s.citation for s in sections] == [
        "Section 39: Amendments",
        "Schedule 1, paragraph 1: Naturalisation under section 6(1)",
        "Schedule 3: Commonwealth Countries",
    ]
    assert sections[2].text == "Australia\nCanada"


def test_text_is_separated_by_provision_without_splitting_amended_words():
    _, sections = parse_legislation_xml(_XML)
    assert sections[1].text == "1 (1) The requirements are—\n(a) good character; and"
