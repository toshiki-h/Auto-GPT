"""click-based CLI entry point for x_poster."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import click

from x_poster import __version__
from x_poster.client import XClient
from x_poster.config import (
    ConfigError,
    db_path,
    load_claude_credentials,
    load_x_credentials,
    personas_dir,
)
from x_poster.generator import TweetGenerator
from x_poster.models import (
    Post,
    STATUS_CANCELLED,
    STATUS_DRAFT,
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_POSTED,
    SOURCE_MANUAL,
    ThreadItem,
)
from x_poster.queue import Queue
from x_poster.sources import longform as longform_source
from x_poster.sources import persona as persona_source
from x_poster.sources import theme as theme_source
from x_poster.sources import url as url_source
from x_poster.thread_parser import parse_thread_file


log = logging.getLogger("x_poster")


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _parse_when(when: str) -> datetime:
    """Parse an ISO 8601 datetime; if naive, assume local tz; convert to UTC."""
    dt = datetime.fromisoformat(when)
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return dt.astimezone(timezone.utc)


def _format_post(post: Post) -> str:
    when = post.scheduled_at.isoformat() if post.scheduled_at else "-"
    src = post.source_kind or "-"
    thread = (
        f"[thread:{post.thread_group_id[:8]}#{post.position}]"
        if post.thread_group_id
        else ""
    )
    head = post.text[:60].replace("\n", " ")
    return f"#{post.id:>5} [{post.status:>9}] [{src:>8}] {thread} @{when}  {head}"


def _post_one(client: XClient, post: Post) -> str:
    media_ids: list[str] = []
    for raw_path in post.media_paths:
        media_ids.append(client.upload_media(Path(raw_path)))
    return client.post_tweet(
        text=post.text,
        media_ids=media_ids or None,
    )


def _execute_pending_now(queue: Queue, client: XClient, post_id: int) -> str:
    post = queue.get(post_id)
    if post is None:
        raise click.ClickException(f"Post id={post_id} not found")
    if post.status != STATUS_PENDING:
        raise click.ClickException(
            f"Post id={post_id} is not pending (status={post.status})"
        )
    if post.thread_group_id:
        return _execute_thread_group(queue, client, post.thread_group_id)
    try:
        tweet_id = _post_one(client, post)
    except Exception as exc:
        queue.mark_failed(post.id, str(exc))
        raise
    queue.mark_posted(post.id, tweet_id)
    return tweet_id


def _execute_thread_group(queue: Queue, client: XClient, thread_group_id: str) -> str:
    items = queue.get_thread(thread_group_id)
    if not items:
        raise click.ClickException(f"Thread group {thread_group_id} not found")
    last_tweet_id: Optional[str] = None
    first_tweet_id: Optional[str] = None
    for item in items:
        if item.status != STATUS_PENDING:
            continue
        try:
            media_ids = [client.upload_media(Path(p)) for p in item.media_paths]
            tweet_id = client.post_tweet(
                text=item.text,
                media_ids=media_ids or None,
                in_reply_to_tweet_id=last_tweet_id,
            )
        except Exception as exc:
            queue.mark_failed(item.id, str(exc))
            raise
        queue.mark_posted(item.id, tweet_id)
        last_tweet_id = tweet_id
        if first_tweet_id is None:
            first_tweet_id = tweet_id
    if first_tweet_id is None:
        raise click.ClickException(
            f"Thread group {thread_group_id} had no pending items"
        )
    return first_tweet_id


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


@click.group()
@click.option("--verbose", "-v", is_flag=True, help="Enable debug logging.")
@click.version_option(__version__, prog_name="x_poster")
@click.pass_context
def cli(ctx: click.Context, verbose: bool) -> None:
    """X (Twitter) content planning and auto-posting tool."""
    _setup_logging(verbose)
    ctx.ensure_object(dict)
    ctx.obj["queue"] = Queue(db_path())


def _x_client() -> XClient:
    try:
        return XClient(load_x_credentials())
    except ConfigError as e:
        raise click.ClickException(str(e))


def _generator() -> TweetGenerator:
    try:
        return TweetGenerator(load_claude_credentials())
    except ConfigError as e:
        raise click.ClickException(str(e))


# ---- direct posting (bypasses queue) ----


@cli.command()
@click.argument("text")
@click.option(
    "--media",
    "media_paths",
    multiple=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Attach a media file (repeatable, max 4).",
)
def post(text: str, media_paths: tuple[Path, ...]) -> None:
    """Post a single tweet immediately."""
    client = _x_client()
    media_ids = [client.upload_media(p) for p in media_paths]
    tweet_id = client.post_tweet(text=text, media_ids=media_ids or None)
    click.echo(f"Posted tweet id={tweet_id}")


@cli.command()
@click.argument("file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
def thread(file: Path) -> None:
    """Post a thread directly from a file (no draft step)."""
    items = parse_thread_file(file)
    client = _x_client()
    last_id: Optional[str] = None
    first_id: Optional[str] = None
    for i, item in enumerate(items):
        media_ids = [client.upload_media(p) for p in item.media_paths]
        tweet_id = client.post_tweet(
            text=item.text,
            media_ids=media_ids or None,
            in_reply_to_tweet_id=last_id,
        )
        click.echo(f"  [{i + 1}/{len(items)}] posted id={tweet_id}")
        if first_id is None:
            first_id = tweet_id
        last_id = tweet_id
    click.echo(f"Thread root: id={first_id}")


# ---- generation (writes drafts) ----


@cli.group()
def generate() -> None:
    """Generate draft tweets via Claude API."""


@generate.command("theme")
@click.argument("text")
@click.pass_context
def generate_theme(ctx: click.Context, text: str) -> None:
    """Generate a draft from a freeform theme/keyword."""
    queue: Queue = ctx.obj["queue"]
    gen = _generator()
    draft_id = theme_source.generate_from_theme(text, gen, queue)
    click.echo(f"Draft created id={draft_id}")
    _show_post(queue, draft_id)


@generate.command("url")
@click.argument("link")
@click.pass_context
def generate_url(ctx: click.Context, link: str) -> None:
    """Generate a draft by summarizing an article at a URL."""
    queue: Queue = ctx.obj["queue"]
    gen = _generator()
    draft_id = url_source.generate_from_url(link, gen, queue)
    click.echo(f"Draft created id={draft_id}")
    _show_post(queue, draft_id)


@generate.command("longform")
@click.argument("file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--max-tweets", default=10, show_default=True, type=int)
@click.pass_context
def generate_longform(ctx: click.Context, file: Path, max_tweets: int) -> None:
    """Generate a thread draft from a long-form file."""
    queue: Queue = ctx.obj["queue"]
    gen = _generator()
    group_id = longform_source.generate_thread_from_longform(
        file, gen, queue, max_tweets=max_tweets
    )
    click.echo(f"Thread draft created group={group_id}")
    posts = queue.get_thread(group_id)
    for p in posts:
        click.echo(_format_post(p))


@generate.command("persona")
@click.argument("name")
@click.pass_context
def generate_persona(ctx: click.Context, name: str) -> None:
    """Generate a draft from a persona configuration."""
    queue: Queue = ctx.obj["queue"]
    gen = _generator()
    draft_id = persona_source.generate_from_persona(
        name, personas_dir(), gen, queue
    )
    click.echo(f"Draft created id={draft_id}")
    _show_post(queue, draft_id)


# ---- draft review ----


@cli.command("drafts")
@click.pass_context
def list_drafts(ctx: click.Context) -> None:
    """List all draft tweets awaiting review."""
    queue: Queue = ctx.obj["queue"]
    rows = queue.list_drafts()
    if not rows:
        click.echo("(no drafts)")
        return
    for p in rows:
        click.echo(_format_post(p))


@cli.command("show")
@click.argument("post_id", type=int)
@click.pass_context
def show(ctx: click.Context, post_id: int) -> None:
    """Show full text of a single post (or all rows of a thread)."""
    _show_post(ctx.obj["queue"], post_id)


def _show_post(queue: Queue, post_id: int) -> None:
    p = queue.get(post_id)
    if p is None:
        raise click.ClickException(f"Post id={post_id} not found")
    if p.thread_group_id:
        for item in queue.get_thread(p.thread_group_id):
            _print_post_full(item)
    else:
        _print_post_full(p)


def _print_post_full(p: Post) -> None:
    click.echo("-" * 60)
    click.echo(f"id        : {p.id}")
    click.echo(f"status    : {p.status}")
    click.echo(f"source    : {p.source_kind or '-'}")
    if p.thread_group_id:
        click.echo(f"thread    : {p.thread_group_id} (#{p.position})")
    if p.scheduled_at:
        click.echo(f"scheduled : {p.scheduled_at.isoformat()}")
    if p.source_meta:
        click.echo(f"meta      : {json.dumps(p.source_meta, ensure_ascii=False)}")
    if p.media_paths:
        click.echo(f"media     : {p.media_paths}")
    click.echo(f"chars     : {len(p.text)}")
    click.echo("text:")
    click.echo(p.text)


@cli.command("edit")
@click.argument("post_id", type=int)
@click.option("--text", "new_text", help="New tweet body. If omitted, opens $EDITOR.")
@click.pass_context
def edit(ctx: click.Context, post_id: int, new_text: Optional[str]) -> None:
    """Edit the text of a draft tweet."""
    queue: Queue = ctx.obj["queue"]
    if new_text is None:
        existing = queue.get(post_id)
        if existing is None:
            raise click.ClickException(f"Post id={post_id} not found")
        new_text = click.edit(existing.text)
        if new_text is None:
            raise click.ClickException("No changes made")
        new_text = new_text.rstrip("\n")
    try:
        queue.update_text(post_id, new_text)
    except LookupError as e:
        raise click.ClickException(str(e))
    click.echo(f"Updated draft id={post_id}")


@cli.command("approve")
@click.argument("post_id", type=int)
@click.option(
    "--at",
    "when",
    default=None,
    help="ISO 8601 datetime to schedule for. Omit to post immediately.",
)
@click.pass_context
def approve(ctx: click.Context, post_id: int, when: Optional[str]) -> None:
    """Approve a draft. With --at, schedule it; without, post immediately."""
    queue: Queue = ctx.obj["queue"]
    scheduled_at = _parse_when(when) if when else None
    affected = queue.approve(post_id, scheduled_at)
    if scheduled_at is None:
        client = _x_client()
        first = affected[0]
        if first.thread_group_id:
            tweet_id = _execute_thread_group(queue, client, first.thread_group_id)
        else:
            tweet_id = _execute_pending_now(queue, client, first.id)
        click.echo(f"Posted tweet id={tweet_id}")
    else:
        click.echo(
            f"Approved {len(affected)} post(s) for {scheduled_at.isoformat()}"
        )


@cli.command("reject")
@click.argument("post_id", type=int)
@click.pass_context
def reject(ctx: click.Context, post_id: int) -> None:
    """Reject a draft (marks it cancelled)."""
    queue: Queue = ctx.obj["queue"]
    try:
        queue.reject(post_id)
    except (LookupError, ValueError) as e:
        raise click.ClickException(str(e))
    click.echo(f"Rejected draft id={post_id}")


# ---- scheduled queue ----


@cli.command("schedule")
@click.argument("text")
@click.option("--at", "when", required=True, help="ISO 8601 datetime.")
@click.option(
    "--media",
    "media_paths",
    multiple=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
)
@click.pass_context
def schedule(
    ctx: click.Context,
    text: str,
    when: str,
    media_paths: tuple[Path, ...],
) -> None:
    """Schedule a manually-written tweet for later posting."""
    queue: Queue = ctx.obj["queue"]
    scheduled_at = _parse_when(when)
    draft_id = queue.save_draft(
        text=text,
        media_paths=[str(p) for p in media_paths],
        source_kind=SOURCE_MANUAL,
        source_meta={},
    )
    queue.approve(draft_id, scheduled_at)
    click.echo(f"Scheduled id={draft_id} for {scheduled_at.isoformat()}")


@cli.command("schedule-thread")
@click.argument("file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--at", "when", required=True, help="ISO 8601 datetime.")
@click.pass_context
def schedule_thread(ctx: click.Context, file: Path, when: str) -> None:
    """Schedule a thread (parsed from FILE) for later posting."""
    queue: Queue = ctx.obj["queue"]
    items = parse_thread_file(file)
    scheduled_at = _parse_when(when)
    group_id = queue.save_thread_draft(
        items=[ThreadItem(text=i.text, media_paths=i.media_paths) for i in items],
        source_kind=SOURCE_MANUAL,
        source_meta={"path": str(file)},
    )
    first = queue.get_thread(group_id)[0]
    queue.approve(first.id, scheduled_at)
    click.echo(
        f"Scheduled thread group={group_id} ({len(items)} tweets) for "
        f"{scheduled_at.isoformat()}"
    )


@cli.command("list")
@click.option("--all", "show_all", is_flag=True, help="Show every status.")
@click.pass_context
def list_pending(ctx: click.Context, show_all: bool) -> None:
    """List pending (or all) scheduled posts."""
    queue: Queue = ctx.obj["queue"]
    rows = queue.list_all() if show_all else queue.list_pending()
    if not rows:
        click.echo("(none)")
        return
    for p in rows:
        click.echo(_format_post(p))


@cli.command("cancel")
@click.argument("post_id", type=int)
@click.pass_context
def cancel(ctx: click.Context, post_id: int) -> None:
    """Cancel a pending scheduled post."""
    queue: Queue = ctx.obj["queue"]
    try:
        queue.cancel(post_id)
    except (LookupError, ValueError) as e:
        raise click.ClickException(str(e))
    click.echo(f"Cancelled id={post_id}")


@cli.command("run-due")
@click.option(
    "--dry-run",
    is_flag=True,
    help="List due posts without calling the X API.",
)
@click.pass_context
def run_due(ctx: click.Context, dry_run: bool) -> None:
    """Process all pending posts whose scheduled time has arrived (cron-friendly)."""
    queue: Queue = ctx.obj["queue"]
    due = queue.fetch_due(datetime.now(timezone.utc))
    if not due:
        click.echo("(no due posts)")
        return
    if dry_run:
        for p in due:
            click.echo(f"DRY RUN: would post {_format_post(p)}")
        return

    client = _x_client()
    handled_threads: set[str] = set()
    posted = 0
    failed = 0
    for p in due:
        try:
            if p.thread_group_id:
                if p.thread_group_id in handled_threads:
                    continue
                handled_threads.add(p.thread_group_id)
                tweet_id = _execute_thread_group(queue, client, p.thread_group_id)
            else:
                tweet_id = _execute_pending_now(queue, client, p.id)
            click.echo(f"Posted #{p.id} -> tweet {tweet_id}")
            posted += 1
        except Exception as exc:
            click.echo(f"FAILED #{p.id}: {exc}", err=True)
            failed += 1
    click.echo(f"Done: {posted} posted, {failed} failed")


if __name__ == "__main__":
    cli()
