"""Apply addresses come from the posting. Nothing here sends mail."""

from __future__ import annotations

from app.tools.greenhouse import fixture_apply_email, list_openings
from app.tools.job_email import apply_email_from_text, clean_email, posting_apply_email
from app.tools.job_parser import parse_job_description
from tests.graph.support import settings


def test_clean_email_accepts_one_address_only() -> None:
    """A bare address is kept. Surrounding words are dropped."""
    assert clean_email(" jobs@northwind.example ") == "jobs@northwind.example"
    assert clean_email("write to jobs@northwind.example") == ""


def test_hinted_apply_address_wins() -> None:
    """An address next to apply is preferred over an earlier unrelated address."""
    text = "Questions: press@northwind.example. Apply by email to jobs@northwind.example."
    assert apply_email_from_text(text) == "jobs@northwind.example"


def test_explicit_field_beats_the_description() -> None:
    """The posting field is used even when the description names another address."""
    chosen = posting_apply_email("jobs@cedar.example", "Write to other@cedar.example")
    assert chosen == "jobs@cedar.example"


def test_fixture_opening_carries_the_apply_email() -> None:
    """The sample Northwind job publishes the address the draft should use."""
    listed = list_openings("northwind", settings())
    job = listed["jobs"][0]
    assert job["apply_email"] == "jobs@northwind.example"


def test_indexed_sample_role_keeps_its_file_email() -> None:
    """The development role stores the apply address beside the posting text."""
    assert fixture_apply_email("dev102") == "apply@lab.example"
    assert fixture_apply_email("146673") == ""


def test_parser_reads_an_email_line() -> None:
    """A pasted posting can name the apply address on its own line."""
    parsed = parse_job_description(
        "company: Northwind Labs\ntitle: Backend engineer\nemail: jobs@northwind.example\ndescription: Python"
    )
    assert parsed["ok"] is True
    job = parsed["job"]
    assert isinstance(job, dict)
    assert job["apply_email"] == "jobs@northwind.example"
