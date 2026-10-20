import pytest

from interviewer.ingest import extract_html


def test_opt_in_responsive_duplicate_removal_retains_source_text():
    paragraph = "A customer must have a problem and evidence of willingness to change behavior. " * 6
    other = "A different business model needs its own evidence of who pays and why. " * 6
    payload = f"<main><h2>Problem</h2><p>{paragraph}</p><h2>Problem</h2><p>{paragraph}</p><h2>Diagram</h2><p>Do people care?</p><h2>Payment</h2><p>{other}</p></main>".encode()
    source = {"title": "Framework"}
    assert len(extract_html(payload, source)) == 4
    result = extract_html(payload, {**source, "deduplicate_paragraphs": True, "min_section_words": 30})
    assert [s["section"] for s in result] == ["Problem", "Payment"]
    assert result[0]["text"] == paragraph.strip()
    assert result[1]["text"] == other.strip()


def test_transcript_window_preserves_speaker_and_timestamp_and_excludes_other_turns():
    useful = "Founder [02:00] – We tested the operating model and customer willingness to pay. " * 10
    payload = f"<main><h2>Transcript</h2><p>Host [00:00] – Introduction</p><p>{useful}</p><p>Host [20:00] – Wrap up</p></main>".encode()
    result = extract_html(payload, {"title": "Case", "transcript_window_seconds": [60, 600]})
    assert result == [{"section": "Transcript", "text": useful.strip()}]
    with pytest.raises(ValueError, match="no timestamped text"):
        extract_html(payload, {"title": "Case", "transcript_window_seconds": [601, 900]})
