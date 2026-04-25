from unittest.mock import MagicMock

import pytest

from x_poster.config import ClaudeCredentials
from x_poster.generator import (
    GenerationError,
    SingleTweetOutput,
    ThreadOutput,
    TweetGenerator,
)
from x_poster.models import Persona


@pytest.fixture
def creds():
    return ClaudeCredentials(api_key="sk-test", model="claude-opus-4-7")


def _parsed(output):
    """Build a fake parse() return value with .parsed_output set."""
    resp = MagicMock()
    resp.parsed_output = output
    return resp


def test_generate_single_returns_text(creds):
    client = MagicMock()
    client.messages.parse.return_value = _parsed(SingleTweetOutput(text="hi there"))
    gen = TweetGenerator(creds, client=client)
    out = gen.generate_single(brief="say hi")
    assert out == "hi there"
    call = client.messages.parse.call_args
    # Verify cache_control is set on the persona block (second system block)
    system = call.kwargs["system"]
    assert system[1]["cache_control"] == {"type": "ephemeral"}
    # Verify model and adaptive thinking
    assert call.kwargs["model"] == "claude-opus-4-7"
    assert call.kwargs["thinking"] == {"type": "adaptive"}


def test_generate_single_persona_added_to_system(creds):
    client = MagicMock()
    client.messages.parse.return_value = _parsed(SingleTweetOutput(text="ok"))
    gen = TweetGenerator(creds, client=client)
    persona = Persona(name="alpha", tone="formal", topics=["python"])
    gen.generate_single(brief="x", persona=persona)
    system_text = client.messages.parse.call_args.kwargs["system"][1]["text"]
    assert "Persona: alpha" in system_text
    assert "formal" in system_text
    assert "python" in system_text


def test_generate_single_retries_on_overlength(creds):
    too_long = "あ" * 281
    fine = "短い投稿"
    client = MagicMock()
    client.messages.parse.side_effect = [
        _parsed(SingleTweetOutput(text=too_long)),
        _parsed(SingleTweetOutput(text=fine)),
    ]
    gen = TweetGenerator(creds, client=client)
    out = gen.generate_single(brief="hi")
    assert out == fine
    assert client.messages.parse.call_count == 2


def test_generate_single_gives_up_after_retries(creds):
    too_long = "x" * 281
    client = MagicMock()
    client.messages.parse.return_value = _parsed(SingleTweetOutput(text=too_long))
    gen = TweetGenerator(creds, client=client)
    with pytest.raises(GenerationError):
        gen.generate_single(brief="hi")


def test_generate_thread_returns_list(creds):
    client = MagicMock()
    client.messages.parse.return_value = _parsed(
        ThreadOutput(tweets=["one", "two", "three"])
    )
    gen = TweetGenerator(creds, client=client)
    out = gen.generate_thread(brief="hi", max_tweets=5)
    assert out == ["one", "two", "three"]


def test_generate_thread_truncates_to_max(creds):
    client = MagicMock()
    client.messages.parse.return_value = _parsed(
        ThreadOutput(tweets=[f"t{i}" for i in range(10)])
    )
    gen = TweetGenerator(creds, client=client)
    out = gen.generate_thread(brief="hi", max_tweets=3)
    assert len(out) == 3


def test_generate_passes_recent_posts(creds):
    client = MagicMock()
    client.messages.parse.return_value = _parsed(SingleTweetOutput(text="ok"))
    gen = TweetGenerator(creds, client=client)
    gen.generate_single(brief="x", recent_posts=["yesterday's tweet"])
    user_msg = client.messages.parse.call_args.kwargs["messages"][0]["content"]
    assert "yesterday's tweet" in user_msg
