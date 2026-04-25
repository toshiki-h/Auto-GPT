from datetime import datetime, timedelta, timezone

import pytest

from x_poster.models import (
    STATUS_CANCELLED,
    STATUS_DRAFT,
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_POSTED,
    ThreadItem,
)


def test_save_and_get_draft(queue):
    draft_id = queue.save_draft(
        text="hello",
        media_paths=["a.png"],
        source_kind="theme",
        source_meta={"theme": "x"},
    )
    p = queue.get(draft_id)
    assert p is not None
    assert p.text == "hello"
    assert p.media_paths == ["a.png"]
    assert p.status == STATUS_DRAFT
    assert p.source_kind == "theme"
    assert p.source_meta == {"theme": "x"}
    assert p.thread_group_id is None


def test_save_thread_draft_groups_rows(queue):
    items = [ThreadItem(text="one"), ThreadItem(text="two"), ThreadItem(text="three")]
    group = queue.save_thread_draft(items, source_kind="longform", source_meta={})
    rows = queue.get_thread(group)
    assert len(rows) == 3
    assert [r.position for r in rows] == [0, 1, 2]
    assert [r.text for r in rows] == ["one", "two", "three"]
    assert all(r.thread_group_id == group for r in rows)


def test_approve_single_immediate(queue):
    draft_id = queue.save_draft(text="hi")
    affected = queue.approve(draft_id, scheduled_at=None)
    assert len(affected) == 1
    assert affected[0].status == STATUS_PENDING
    assert affected[0].scheduled_at is not None


def test_approve_thread_marks_all_pending(queue):
    items = [ThreadItem(text=f"t{i}") for i in range(3)]
    group = queue.save_thread_draft(items)
    first = queue.get_thread(group)[0]
    when = datetime.now(timezone.utc) + timedelta(hours=1)
    affected = queue.approve(first.id, scheduled_at=when)
    assert len(affected) == 3
    assert all(a.status == STATUS_PENDING for a in affected)
    assert all(a.scheduled_at is not None for a in affected)


def test_reject_blocks_non_draft(queue):
    draft_id = queue.save_draft(text="x")
    queue.approve(draft_id, scheduled_at=None)
    with pytest.raises(ValueError):
        queue.reject(draft_id)


def test_cancel_pending(queue):
    draft_id = queue.save_draft(text="x")
    when = datetime.now(timezone.utc) + timedelta(hours=1)
    queue.approve(draft_id, scheduled_at=when)
    queue.cancel(draft_id)
    assert queue.get(draft_id).status == STATUS_CANCELLED


def test_fetch_due_returns_only_past(queue):
    past_id = queue.save_draft(text="past")
    future_id = queue.save_draft(text="future")
    queue.approve(past_id, scheduled_at=datetime.now(timezone.utc) - timedelta(minutes=1))
    queue.approve(future_id, scheduled_at=datetime.now(timezone.utc) + timedelta(hours=1))
    due = queue.fetch_due(datetime.now(timezone.utc))
    ids = [p.id for p in due]
    assert past_id in ids
    assert future_id not in ids


def test_mark_posted_and_failed(queue):
    draft_id = queue.save_draft(text="x")
    queue.approve(draft_id, scheduled_at=None)
    queue.mark_posted(draft_id, "tw_123")
    p = queue.get(draft_id)
    assert p.status == STATUS_POSTED
    assert p.posted_tweet_id == "tw_123"
    assert p.posted_at is not None

    other = queue.save_draft(text="y")
    queue.approve(other, scheduled_at=None)
    queue.mark_failed(other, "boom")
    p2 = queue.get(other)
    assert p2.status == STATUS_FAILED
    assert p2.error == "boom"


def test_recent_posted_texts_filters_by_window(queue):
    a = queue.save_draft(text="recent text")
    queue.approve(a, scheduled_at=None)
    queue.mark_posted(a, "tw_a")
    texts = queue.recent_posted_texts(days=7)
    assert "recent text" in texts


def test_update_text_only_drafts(queue):
    draft_id = queue.save_draft(text="old")
    queue.update_text(draft_id, "new")
    assert queue.get(draft_id).text == "new"
    queue.approve(draft_id, scheduled_at=None)
    with pytest.raises(LookupError):
        queue.update_text(draft_id, "even newer")


def test_list_drafts_pending(queue):
    a = queue.save_draft(text="draft")
    b = queue.save_draft(text="pending")
    queue.approve(b, scheduled_at=None)
    drafts = queue.list_drafts()
    pending = queue.list_pending()
    assert {p.id for p in drafts} == {a}
    assert {p.id for p in pending} == {b}
