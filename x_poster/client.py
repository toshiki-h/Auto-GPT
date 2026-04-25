"""X (Twitter) API client using OAuth 1.0a User Context."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from requests_oauthlib import OAuth1Session

from x_poster.config import XCredentials


TWEETS_ENDPOINT = "https://api.twitter.com/2/tweets"
MEDIA_UPLOAD_ENDPOINT = "https://upload.twitter.com/1.1/media/upload.json"

MAX_MEDIA_BYTES = 5 * 1024 * 1024  # 5MB simple-upload limit for images
MAX_MEDIA_PER_TWEET = 4


class XAPIError(RuntimeError):
    def __init__(self, status: int, body: str):
        super().__init__(f"X API error {status}: {body}")
        self.status = status
        self.body = body


class XClient:
    def __init__(self, creds: XCredentials, session: Optional[OAuth1Session] = None):
        self._session = session or OAuth1Session(
            client_key=creds.api_key,
            client_secret=creds.api_secret,
            resource_owner_key=creds.access_token,
            resource_owner_secret=creds.access_token_secret,
        )

    def upload_media(self, path: Path) -> str:
        path = Path(path)
        if not path.is_file():
            raise FileNotFoundError(f"Media file not found: {path}")
        size = path.stat().st_size
        if size > MAX_MEDIA_BYTES:
            raise XAPIError(
                0,
                f"Media file {path} is {size} bytes; exceeds simple-upload limit "
                f"({MAX_MEDIA_BYTES}). Chunked upload is not yet supported.",
            )
        with path.open("rb") as f:
            response = self._session.post(
                MEDIA_UPLOAD_ENDPOINT,
                files={"media": f},
            )
        if response.status_code >= 300:
            raise XAPIError(response.status_code, response.text)
        data = response.json()
        media_id = data.get("media_id_string") or str(data.get("media_id"))
        if not media_id:
            raise XAPIError(response.status_code, f"No media_id in response: {data}")
        return media_id

    def post_tweet(
        self,
        text: str,
        media_ids: Optional[list[str]] = None,
        in_reply_to_tweet_id: Optional[str] = None,
    ) -> str:
        if media_ids and len(media_ids) > MAX_MEDIA_PER_TWEET:
            raise ValueError(
                f"X allows at most {MAX_MEDIA_PER_TWEET} media per tweet"
            )
        payload: dict = {"text": text}
        if media_ids:
            payload["media"] = {"media_ids": list(media_ids)}
        if in_reply_to_tweet_id:
            payload["reply"] = {"in_reply_to_tweet_id": in_reply_to_tweet_id}
        response = self._session.post(TWEETS_ENDPOINT, json=payload)
        if response.status_code >= 300:
            raise XAPIError(response.status_code, response.text)
        data = response.json()
        tweet_id = (data.get("data") or {}).get("id")
        if not tweet_id:
            raise XAPIError(response.status_code, f"No tweet id in response: {data}")
        return str(tweet_id)
