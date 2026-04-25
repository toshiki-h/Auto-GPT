from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from x_poster.models import (
    SOURCE_LONGFORM,
    SOURCE_PERSONA,
    SOURCE_THEME,
    SOURCE_URL,
)
from x_poster.sources import longform, persona, theme, url


def _gen(returns_single=None, returns_thread=None):
    g = MagicMock()
    if returns_single is not None:
        g.generate_single.return_value = returns_single
    if returns_thread is not None:
        g.generate_thread.return_value = returns_thread
    return g


def test_theme_creates_draft(queue):
    g = _gen(returns_single="hello tweet")
    draft_id = theme.generate_from_theme("AI news", g, queue)
    p = queue.get(draft_id)
    assert p.text == "hello tweet"
    assert p.source_kind == SOURCE_THEME
    assert p.source_meta == {"theme": "AI news"}


def test_theme_rejects_empty():
    with pytest.raises(ValueError):
        theme.generate_from_theme("   ", _gen(returns_single="x"), MagicMock())


def test_longform_creates_thread_draft(tmp_path, queue):
    f = tmp_path / "doc.md"
    f.write_text("# Title\n\nA long body here.", encoding="utf-8")
    g = _gen(returns_thread=["t1", "t2", "t3"])
    group_id = longform.generate_thread_from_longform(f, g, queue, max_tweets=5)
    rows = queue.get_thread(group_id)
    assert [r.text for r in rows] == ["t1", "t2", "t3"]
    assert rows[0].source_kind == SOURCE_LONGFORM
    assert rows[0].source_meta == {"path": str(f)}


def test_longform_rejects_empty(tmp_path, queue):
    f = tmp_path / "empty.md"
    f.write_text("\n\n", encoding="utf-8")
    with pytest.raises(ValueError):
        longform.generate_thread_from_longform(f, _gen(returns_thread=["t"]), queue)


def test_persona_loads_yaml_and_passes_recent(tmp_path, queue):
    pdir = tmp_path / "personas"
    pdir.mkdir()
    (pdir / "tw.yaml").write_text(
        "name: tw\ntone: dry\ntopics:\n- python\n", encoding="utf-8"
    )

    # seed a recent posted text
    a = queue.save_draft(text="recent")
    queue.approve(a, scheduled_at=None)
    queue.mark_posted(a, "tw_a")

    g = _gen(returns_single="generated tweet")
    draft_id = persona.generate_from_persona("tw", pdir, g, queue)
    p = queue.get(draft_id)
    assert p.text == "generated tweet"
    assert p.source_kind == SOURCE_PERSONA
    assert p.source_meta == {"persona": "tw"}

    # Verify recent posts are passed to the generator
    kwargs = g.generate_single.call_args.kwargs
    assert "recent" in kwargs["recent_posts"]


def test_persona_missing_file_raises(tmp_path, queue):
    with pytest.raises(FileNotFoundError):
        persona.generate_from_persona("nope", tmp_path, _gen(returns_single="x"), queue)


def test_url_source_uses_fetched_article(queue):
    g = _gen(returns_single="summary tweet")
    fake_article = ("Big News", "This is the article body. " * 20)
    with patch.object(url, "fetch_article", return_value=fake_article) as mock_fetch:
        draft_id = url.generate_from_url("https://example.com/x", g, queue)
    mock_fetch.assert_called_once_with("https://example.com/x")
    p = queue.get(draft_id)
    assert p.text == "summary tweet"
    assert p.source_kind == SOURCE_URL
    assert p.source_meta == {"url": "https://example.com/x", "title": "Big News"}
    # Brief includes the title and excerpt
    brief = g.generate_single.call_args.kwargs["brief"]
    assert "Big News" in brief
    assert "This is the article body." in brief
