"""Tests for the ``deerflow threads list`` command (planning + dispatch)."""

import json

import pytest

from deerflow.tui import cli
from deerflow.tui.cli import plan_launch


def plan(argv):
    return plan_launch(argv, stdin_isatty=True, stdout_isatty=True, env={})


# --------------------------------------------------------------------------- #
# Planning
# --------------------------------------------------------------------------- #


def test_threads_list_selects_the_threads_mode():
    p = plan(["threads", "list"])
    assert p.mode == "threads"
    assert p.threads_limit == 10
    assert p.threads_sort == "created_at"
    assert p.threads_json is False


def test_threads_list_accepts_limit_sort_and_json():
    p = plan(["threads", "list", "--limit", "3", "--sort", "updated_at", "--json"])
    assert p.mode == "threads"
    assert p.threads_limit == 3
    assert p.threads_sort == "updated_at"
    assert p.threads_json is True


@pytest.mark.parametrize("value", ["0", "-1", "many"])
def test_threads_list_rejects_a_non_positive_limit(value):
    with pytest.raises(SystemExit):
        plan(["threads", "list", "--limit", value])


def test_threads_list_rejects_an_unknown_sort_key():
    with pytest.raises(SystemExit):
        plan(["threads", "list", "--sort", "title"])


def test_threads_without_a_subcommand_is_an_error():
    with pytest.raises(SystemExit):
        plan(["threads"])


def test_threads_with_an_unknown_subcommand_is_an_error():
    with pytest.raises(SystemExit):
        plan(["threads", "delete"])


def test_a_prompt_starting_with_threads_is_not_treated_as_a_subcommand():
    # "threads" is only a subcommand when it is the whole first word.
    p = plan(["threads are useful"])
    assert p.mode == "tui"
    assert p.message == "threads are useful"


def test_the_positional_message_still_parses_after_a_subcommand_prefix():
    p = plan(["chat", "hello world"])
    assert p.mode == "tui"
    assert p.message == "hello world"


# --------------------------------------------------------------------------- #
# Dispatch
# --------------------------------------------------------------------------- #


class _FakeSession:
    latest = None

    def __init__(self, threads):
        self.threads = threads
        self.list_kwargs = None
        self.closed = False
        type(self).latest = self

    def list_threads(self, limit=10, sort_by="created_at"):
        self.list_kwargs = {"limit": limit, "sort_by": sort_by}
        return self.threads

    def close(self):
        self.closed = True


def _install(monkeypatch, threads):
    session = _FakeSession(threads)

    def _open_session(persistence=True):
        session.persistence = persistence
        return session

    monkeypatch.setattr("deerflow.tui.session.open_session", _open_session)
    return session


def test_threads_list_prints_one_block_per_thread(monkeypatch, capsys):
    session = _install(
        monkeypatch,
        [
            {
                "thread_id": "thread-one",
                "title": "First",
                "created_at": "2026-01-02T03:04:05+00:00",
                "updated_at": "2026-01-03T03:04:05+00:00",
            }
        ],
    )
    rc = cli.main(["threads", "list"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "thread-one" in out
    assert "First" in out
    assert "2026-01-02 03:04" in out
    assert "2026-01-03 03:04" in out
    assert session.list_kwargs == {"limit": 10, "sort_by": "created_at"}


def test_threads_list_forwards_limit_and_sort(monkeypatch, capsys):
    session = _install(monkeypatch, [])
    rc = cli.main(["threads", "list", "--limit", "5", "--sort", "updated_at"])
    assert rc == 0
    assert session.list_kwargs == {"limit": 5, "sort_by": "updated_at"}


def test_threads_list_reports_an_empty_list(monkeypatch, capsys):
    _install(monkeypatch, [])
    rc = cli.main(["threads", "list"])
    assert rc == 0
    assert capsys.readouterr().out.strip() == "No threads found."


def test_threads_list_json_emits_the_thread_list(monkeypatch, capsys):
    _install(
        monkeypatch,
        [
            {
                "thread_id": "thread-one",
                "title": "First",
                "created_at": "2026-01-02T03:04:05+00:00",
                "updated_at": "2026-01-03T03:04:05+00:00",
                "latest_checkpoint_id": "cp-1",
            }
        ],
    )
    rc = cli.main(["threads", "list", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload == [
        {
            "thread_id": "thread-one",
            "title": "First",
            "created_at": "2026-01-02T03:04:05+00:00",
            "updated_at": "2026-01-03T03:04:05+00:00",
            "latest_checkpoint_id": "cp-1",
        }
    ]


def test_threads_list_json_emits_an_empty_array(monkeypatch, capsys):
    _install(monkeypatch, [])
    rc = cli.main(["threads", "list", "--json"])
    assert rc == 0
    assert json.loads(capsys.readouterr().out) == []


def test_threads_list_survives_a_missing_timestamp(monkeypatch, capsys):
    _install(monkeypatch, [{"thread_id": "thread-one", "title": None}])
    rc = cli.main(["threads", "list"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "unknown" in out
    assert "(untitled)" in out


def test_threads_list_reports_a_lookup_failure(monkeypatch, capsys):
    class _Boom:
        def list_threads(self, limit=10, sort_by="created_at"):
            raise RuntimeError("checkpointer unavailable")

        def close(self):
            pass

    monkeypatch.setattr("deerflow.tui.session.open_session", lambda persistence=True: _Boom())
    rc = cli.main(["threads", "list"])
    assert rc == 1
    assert "checkpointer unavailable" in capsys.readouterr().err
