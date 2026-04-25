from pathlib import Path
from unittest.mock import MagicMock

import pytest

from x_poster.client import (
    MEDIA_UPLOAD_ENDPOINT,
    TWEETS_ENDPOINT,
    XAPIError,
    XClient,
)
from x_poster.config import XCredentials


@pytest.fixture
def creds():
    return XCredentials(
        api_key="ck", api_secret="cs", access_token="at", access_token_secret="ats"
    )


def _ok_response(status=200, json_body=None):
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = json_body or {}
    resp.text = ""
    return resp


def test_post_tweet_simple(creds):
    session = MagicMock()
    session.post.return_value = _ok_response(201, {"data": {"id": "tw_1"}})
    client = XClient(creds, session=session)
    tweet_id = client.post_tweet(text="hello")
    assert tweet_id == "tw_1"
    session.post.assert_called_once()
    args, kwargs = session.post.call_args
    assert args[0] == TWEETS_ENDPOINT
    assert kwargs["json"] == {"text": "hello"}


def test_post_tweet_with_media_and_reply(creds):
    session = MagicMock()
    session.post.return_value = _ok_response(201, {"data": {"id": "tw_2"}})
    client = XClient(creds, session=session)
    tweet_id = client.post_tweet(
        text="reply", media_ids=["m1", "m2"], in_reply_to_tweet_id="parent"
    )
    assert tweet_id == "tw_2"
    payload = session.post.call_args.kwargs["json"]
    assert payload["text"] == "reply"
    assert payload["media"] == {"media_ids": ["m1", "m2"]}
    assert payload["reply"] == {"in_reply_to_tweet_id": "parent"}


def test_post_tweet_error_raises(creds):
    session = MagicMock()
    err = MagicMock()
    err.status_code = 400
    err.text = "bad"
    session.post.return_value = err
    client = XClient(creds, session=session)
    with pytest.raises(XAPIError) as ei:
        client.post_tweet(text="hi")
    assert ei.value.status == 400


def test_upload_media(tmp_path, creds):
    f = tmp_path / "img.png"
    f.write_bytes(b"\x89PNG fake")
    session = MagicMock()
    session.post.return_value = _ok_response(200, {"media_id_string": "mid_42"})
    client = XClient(creds, session=session)
    media_id = client.upload_media(f)
    assert media_id == "mid_42"
    args, kwargs = session.post.call_args
    assert args[0] == MEDIA_UPLOAD_ENDPOINT
    assert "files" in kwargs


def test_upload_media_rejects_oversized(tmp_path, creds):
    big = tmp_path / "big.png"
    big.write_bytes(b"\x00" * (5 * 1024 * 1024 + 1))
    client = XClient(creds, session=MagicMock())
    with pytest.raises(XAPIError):
        client.upload_media(big)


def test_post_tweet_too_many_media(creds):
    client = XClient(creds, session=MagicMock())
    with pytest.raises(ValueError):
        client.post_tweet(text="x", media_ids=["1", "2", "3", "4", "5"])
