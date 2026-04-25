from pathlib import Path

import pytest

from x_poster.thread_parser import parse_thread_text, parse_thread_file


def test_parse_two_simple_tweets():
    text = "Hello world.\n\nSecond tweet."
    items = parse_thread_text(text)
    assert len(items) == 2
    assert items[0].text == "Hello world."
    assert items[1].text == "Second tweet."
    assert items[0].media_paths == []


def test_parse_with_media():
    text = "Tweet with image.\n[media: ./img.png]\n\nNext one."
    items = parse_thread_text(text)
    assert len(items) == 2
    assert items[0].text == "Tweet with image."
    assert items[0].media_paths == [Path("./img.png")]
    assert items[1].media_paths == []


def test_parse_handles_extra_blank_lines():
    text = "\n\nFirst.\n\n\n\nSecond.\n"
    items = parse_thread_text(text)
    assert [i.text for i in items] == ["First.", "Second."]


def test_parse_multiple_media_in_one_block():
    text = "Tweet.\n[media: a.png, b.png, c.png]"
    items = parse_thread_text(text)
    assert len(items) == 1
    assert items[0].media_paths == [Path("a.png"), Path("b.png"), Path("c.png")]


def test_parse_rejects_empty_input():
    with pytest.raises(ValueError):
        parse_thread_text("\n\n   \n")


def test_parse_thread_file(tmp_path):
    f = tmp_path / "thread.txt"
    f.write_text("First.\n\nSecond.\n", encoding="utf-8")
    items = parse_thread_file(f)
    assert [i.text for i in items] == ["First.", "Second."]
