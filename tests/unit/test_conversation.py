"""Follow-up lines stay on the same search. No model and no network."""

from __future__ import annotations

from app.graph.conversation import decision_for_card, is_constraint, ordinal_job_id, search_text
from app.graph.nodes.common import bind_deps
from app.graph.subgraphs.apply_flow import _shortlist
from tests.graph.support import deps_for, job


def test_this_job_keeps_the_earlier_role_and_the_file() -> None:
    """'search for this job' keeps the role already named and the words in the file."""
    from app.graph.conversation import points_at_prior

    assert points_at_prior("כך חפש לי למשרה זאת")
    assert points_at_prior("לפי הקוח")
    assert not points_at_prior("חפש משרות Python בתל אביב")
    text = search_text(
        "כך חפש לי למשרה זאת",
        ["חפש משרות Python בתל אביב"],
        reply="מצאתי משרת Python",
        document="משרת Python בתל אביב בחברת Cedar",
    )
    assert "Python" in text
    assert "תל אביב" in text
    assert "Cedar" in text
    fresh = search_text("חפש משרת Python בתל אביב", ["חפש משרות backend"])
    assert fresh == "חפש משרת Python בתל אביב"


def test_a_constraint_keeps_the_role_and_requires_the_new_place() -> None:
    """'only in Haifa' does not drop the earlier role, and Tel Aviv is left out."""
    ports, _writers = deps_for()
    bind_deps(ports)
    text = search_text("only in haifa", ["Find a backend job"])
    assert "backend" in text
    assert "haifa" in text
    openings = [
        job(job_id="1001"),
        {**job(job_id="2002"), "location": "Haifa", "title": "Backend engineer"},
    ]
    picked = _shortlist(openings, text, required="only in haifa")
    assert [item["job_id"] for item in picked] == ["2002"]
    assert is_constraint("רק בחיפה")
    assert not is_constraint("Find a backend job")


def test_the_first_card_is_a_selection_and_a_stray_line_is_not() -> None:
    """An ordinal or a company name answers the open card. 'another' does not."""
    cards = [
        {"job_id": "1001", "title": "Backend engineer", "company": "Northwind"},
        {"job_id": "2002", "title": "Data engineer", "company": "Cedar"},
    ]
    card = {"type": "select_job", "jobs": cards}
    assert ordinal_job_id("ומה לגבי הראשונה?", cards) == "1001"
    assert decision_for_card("the first one", card) == {"type": "select", "job_id": "1001"}
    assert decision_for_card("Northwind", card) == {"type": "select", "job_id": "1001"}
    assert decision_for_card("only in haifa", card) == {"type": "cancel", "refine": True}
    assert decision_for_card("another", card) == {"type": "cancel", "refine": True}
    assert decision_for_card("approve the draft", {"type": "approve_draft"}) == {"type": "approve"}
    assert decision_for_card("approve the draft", card) == {"type": "cancel", "refine": True}
