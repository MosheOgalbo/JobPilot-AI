"""Per-user cost. No database and no network."""

from __future__ import annotations

from app.db.usage import MemoryUsage, UserTotals, apply_turn, resolve_profile_id


def test_a_turn_bills_only_the_new_part_of_a_thread() -> None:
    """The second snapshot of the same thread does not charge the first part again."""
    first, seen_cost, seen_calls = apply_turn(UserTotals("user-a"), 0.02, 2, 0.0, 0)
    second, later_cost, later_calls = apply_turn(first, 0.05, 4, seen_cost, seen_calls)
    assert first.cost_usd == 0.02
    assert first.run_count == 1
    assert second.cost_usd == 0.05
    assert second.model_calls == 4
    assert second.run_count == 2
    assert later_cost == 0.05
    assert later_calls == 4


def test_two_users_do_not_share_a_total() -> None:
    """Alice's second run stays off Bob's ledger."""
    ledger = MemoryUsage()
    ledger.add("user-a", "thread-a", 0.02, 2)
    ledger.add("user-b", "thread-b", 0.01, 1)
    ledger.add("user-a", "thread-a", 0.05, 4)
    alice = ledger.read("user-a")
    bob = ledger.read("user-b")
    assert alice.cost_usd == 0.05
    assert alice.run_count == 2
    assert bob.cost_usd == 0.01
    assert bob.run_count == 1
    assert ledger.read("user-c").run_count == 0


def test_an_unsafe_id_falls_back_to_the_configured_user() -> None:
    """A space or an empty token is not a separate user."""
    assert resolve_profile_id("user-a", "local-user") == "user-a"
    assert resolve_profile_id("not valid", "local-user") == "local-user"
    assert resolve_profile_id(None, "local-user") == "local-user"
