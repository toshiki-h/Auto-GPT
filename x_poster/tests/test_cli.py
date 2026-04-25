from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from x_poster import cli as cli_module
from x_poster.cli import cli
from x_poster.models import STATUS_CANCELLED, STATUS_DRAFT, STATUS_PENDING


@pytest.fixture
def env(tmp_path, monkeypatch):
    db = tmp_path / "test.db"
    monkeypatch.setenv("X_POSTER_DB_PATH", str(db))
    monkeypatch.setenv("X_API_KEY", "ck")
    monkeypatch.setenv("X_API_SECRET", "cs")
    monkeypatch.setenv("X_ACCESS_TOKEN", "at")
    monkeypatch.setenv("X_ACCESS_TOKEN_SECRET", "ats")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("X_POSTER_PERSONAS_DIR", str(tmp_path / "personas"))
    return tmp_path


def test_drafts_empty(env):
    runner = CliRunner()
    result = runner.invoke(cli, ["drafts"])
    assert result.exit_code == 0
    assert "no drafts" in result.output.lower()


def test_post_invokes_x_client(env):
    fake_client = MagicMock()
    fake_client.post_tweet.return_value = "tw_99"
    fake_client.upload_media.return_value = "mid_1"
    runner = CliRunner()
    with patch.object(cli_module, "_x_client", return_value=fake_client):
        result = runner.invoke(cli, ["post", "hello world"])
    assert result.exit_code == 0, result.output
    fake_client.post_tweet.assert_called_once()
    assert "tw_99" in result.output


def test_generate_theme_creates_draft(env):
    fake_gen = MagicMock()
    fake_gen.generate_single.return_value = "AI tweet"
    runner = CliRunner()
    with patch.object(cli_module, "_generator", return_value=fake_gen):
        result = runner.invoke(cli, ["generate", "theme", "Claude 4.7"])
    assert result.exit_code == 0, result.output
    assert "Draft created" in result.output
    # Draft should now appear in `drafts`
    listing = runner.invoke(cli, ["drafts"])
    assert "AI tweet" in listing.output


def test_approve_immediate_posts(env):
    # Pre-seed a draft
    runner = CliRunner()
    fake_gen = MagicMock()
    fake_gen.generate_single.return_value = "ready to post"
    with patch.object(cli_module, "_generator", return_value=fake_gen):
        result = runner.invoke(cli, ["generate", "theme", "x"])
    # Extract id from output
    draft_id = int(result.output.split("id=")[1].split("\n")[0])

    fake_x = MagicMock()
    fake_x.post_tweet.return_value = "tw_abc"
    with patch.object(cli_module, "_x_client", return_value=fake_x):
        approve = runner.invoke(cli, ["approve", str(draft_id)])
    assert approve.exit_code == 0, approve.output
    assert "tw_abc" in approve.output
    fake_x.post_tweet.assert_called_once()


def test_approve_with_at_schedules(env):
    runner = CliRunner()
    fake_gen = MagicMock()
    fake_gen.generate_single.return_value = "later"
    with patch.object(cli_module, "_generator", return_value=fake_gen):
        result = runner.invoke(cli, ["generate", "theme", "x"])
    draft_id = int(result.output.split("id=")[1].split("\n")[0])

    future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    approve = runner.invoke(cli, ["approve", str(draft_id), "--at", future])
    assert approve.exit_code == 0, approve.output
    assert "Approved" in approve.output


def test_reject(env):
    runner = CliRunner()
    fake_gen = MagicMock()
    fake_gen.generate_single.return_value = "nope"
    with patch.object(cli_module, "_generator", return_value=fake_gen):
        result = runner.invoke(cli, ["generate", "theme", "x"])
    draft_id = int(result.output.split("id=")[1].split("\n")[0])

    rej = runner.invoke(cli, ["reject", str(draft_id)])
    assert rej.exit_code == 0
    listing = runner.invoke(cli, ["drafts"])
    assert "no drafts" in listing.output.lower()


def test_run_due_dry_run(env):
    runner = CliRunner()
    # Seed a pending post in the past
    fake_gen = MagicMock()
    fake_gen.generate_single.return_value = "due"
    with patch.object(cli_module, "_generator", return_value=fake_gen):
        result = runner.invoke(cli, ["generate", "theme", "x"])
    draft_id = int(result.output.split("id=")[1].split("\n")[0])
    past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    runner.invoke(cli, ["approve", str(draft_id), "--at", past])

    res = runner.invoke(cli, ["run-due", "--dry-run"])
    assert res.exit_code == 0
    assert "DRY RUN" in res.output


def test_run_due_executes(env):
    runner = CliRunner()
    fake_gen = MagicMock()
    fake_gen.generate_single.return_value = "due"
    with patch.object(cli_module, "_generator", return_value=fake_gen):
        result = runner.invoke(cli, ["generate", "theme", "x"])
    draft_id = int(result.output.split("id=")[1].split("\n")[0])
    past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    runner.invoke(cli, ["approve", str(draft_id), "--at", past])

    fake_x = MagicMock()
    fake_x.post_tweet.return_value = "tw_due"
    with patch.object(cli_module, "_x_client", return_value=fake_x):
        res = runner.invoke(cli, ["run-due"])
    assert res.exit_code == 0, res.output
    assert "tw_due" in res.output
    assert "1 posted" in res.output


def test_edit_with_text(env):
    runner = CliRunner()
    fake_gen = MagicMock()
    fake_gen.generate_single.return_value = "old text"
    with patch.object(cli_module, "_generator", return_value=fake_gen):
        result = runner.invoke(cli, ["generate", "theme", "x"])
    draft_id = int(result.output.split("id=")[1].split("\n")[0])

    edit = runner.invoke(cli, ["edit", str(draft_id), "--text", "new text"])
    assert edit.exit_code == 0
    show = runner.invoke(cli, ["show", str(draft_id)])
    assert "new text" in show.output
