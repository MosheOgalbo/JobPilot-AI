"""Greetings stay out of the job flows."""

from app.graph.smalltalk import is_attachment_only, is_smalltalk


def test_a_greeting_is_smalltalk_and_a_task_is_not() -> None:
    """Hi is answered locally. A greeting that also names a job still runs."""
    assert is_smalltalk("היי")
    assert is_smalltalk("Hello!")
    assert is_smalltalk("מה נשמע")
    assert not is_smalltalk("היי, מצא משרה")
    assert not is_smalltalk("Find a backend job")


def test_a_saved_file_note_is_not_a_search() -> None:
    """The file note waits for a task. A note plus a job request still runs."""
    assert is_attachment_only("צירפתי את המסמך role.pdf.md. הוא בבנק הראיות.")
    assert is_attachment_only("I attached role.pdf.md. It is in the evidence bank.")
    assert not is_attachment_only("לחפש משרה\n\nצירפתי את המסמך role.pdf.md. הוא בבנק הראיות.")
