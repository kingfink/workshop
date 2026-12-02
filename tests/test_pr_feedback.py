import json
import subprocess

import pytest

import workshop as w
import workshop_modal


def feedback(**values):
    return {
        "id": 21,
        "body": "Use the existing parser.",
        "author_association": "OWNER",
        "user": {"login": "owner", "type": "User"},
        "created_at": "2026-01-02T00:00:00Z",
        **values,
    }


def waiting(fake):
    record = {"finished": "2026-01-01T00:00:00Z", "pr_url": ""}
    fake.set_issue(
        labels=["workshop:waiting"],
        comments=[
            {
                "body": f"**workshop: needs-info**\n\n<!-- workshop-run: {json.dumps(record)} -->",
                "viewerDidAuthor": True,
                "authorAssociation": "OWNER",
            }
        ],
    )
    fake.set(
        prs=[
            {"number": 100, "url": "https://github.com/acme/analytics/pull/100", "head": "workshop/issue-12"}
        ]
    )


@pytest.mark.parametrize("kind", ["comment", "review", "inline"])
def test_pr_feedback_resumes_waiting_issue_and_reaches_modal_agent_once(fake, monkeypatch, kind):
    waiting(fake)
    note = feedback(
        path="parser.py",
        line=7,
        diff_hunk="@@ parser @@",
        state="COMMENTED",
        submitted_at="2026-01-02T00:00:00Z",
    )
    fake.set(pr_feedback={kind: [note]})

    def run_agent(job, cmd, env, prompt, log):
        return subprocess.run(
            cmd, cwd=job.worktree, env=env, input=prompt, stdout=log, stderr=subprocess.STDOUT, text=True
        ).returncode

    monkeypatch.setattr(workshop_modal, "run_agent", run_agent)
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "token")
    assert fake.run("run", "acme/analytics", "--modal") == 0
    assert len(fake.state["agent_runs"]) == 1
    prompt = fake.state["agent_runs"][0]["prompt"]
    assert note["body"] in prompt and "parser.py" in prompt and "@@ parser @@" in prompt
    reply = fake.state["pr_replies"][0]
    endpoint = "pulls/100/comments/21/replies" if kind == "inline" else "issues/100/comments"
    assert reply["endpoint"] == f"repos/acme/analytics/{endpoint}"
    assert "Response on the [pull request]" in fake.state["issue"]["comments"][-1]["body"]
    assert fake.run("run", "acme/analytics", "--modal") == 0
    assert len(fake.state["agent_runs"]) == 1


@pytest.mark.parametrize(
    "kind,note",
    [
        ("comment", feedback(author_association="CONTRIBUTOR")),
        ("inline", feedback(author_association="NONE")),
        ("review", feedback(user={"type": "Bot"})),
        ("review", feedback(state="PENDING")),
        ("comment", feedback(body="<!-- workshop-prepare --> done")),
        ("comment", feedback(body="<!-- workshop-run: {} -->")),
        ("comment", feedback(created_at="2025-12-31T00:00:00Z")),
    ],
)
def test_untrusted_pending_tool_and_old_feedback_does_not_resume(fake, kind, note):
    waiting(fake)
    fake.set(pr_feedback={kind: [note]})
    assert w.runnable_issues("acme/analytics") == []


def test_pending_inline_comments_are_not_supplied_to_the_agent(fake):
    waiting(fake)
    fake.set(
        pr_feedback={
            "review": [feedback(state="PENDING")],
            "inline": [feedback(id=22, pull_request_review_id=21)],
        }
    )
    assert w.issue_pr_feedback("acme/analytics", 12)["feedback"] == []


@pytest.mark.parametrize("values", [{"state": "CLOSED"}, {"fork": True}, {"head": "feature"}])
def test_only_the_open_job_pr_can_resume_an_issue(fake, values):
    waiting(fake)
    fake.set(prs=[{**fake.state["prs"][0], **values}], pr_feedback={"comment": [feedback()]})
    assert w.runnable_issues("acme/analytics") == []


def test_pagination_trust_and_empty_submitted_review(fake):
    waiting(fake)
    fake.set(
        pr_feedback={
            "review": [
                feedback(author_association="NONE", body="untrusted instructions"),
                feedback(id=22, body="", state="CHANGES_REQUESTED", submitted_at="2026-01-02T00:00:00Z"),
            ]
        }
    )
    assert w.runnable_issues("acme/analytics") == [12]
    thread = w.pr_feedback_thread(w.issue_pr_feedback("acme/analytics", 12))
    assert "untrusted instructions" not in thread
    assert "CHANGES_REQUESTED" in thread


def test_feedback_arriving_during_a_run_is_not_consumed(fake, monkeypatch):
    waiting(fake)
    fake.set(pr_feedback={"comment": [feedback()]})
    run_agent = w.Job.run_agent

    def with_reply(job, prompt):
        result = run_agent(job, prompt)
        fake.set(pr_feedback={"comment": [feedback(), feedback(id=22, body="Also handle empty input.")]})
        return result

    monkeypatch.setattr(w.Job, "run_agent", with_reply)
    assert fake.run("run", "acme/analytics") == 0
    assert w.runnable_issues("acme/analytics") == [12]
    assert "Also handle empty input." not in fake.state["agent_runs"][0]["prompt"]


def test_edits_resume_but_reanchoring_does_not(fake):
    waiting(fake)
    fake.set(pr_feedback={"inline": [feedback(line=5)]})
    assert fake.run("run", "acme/analytics") == 0
    fake.set(pr_feedback={"inline": [feedback(line=6, updated_at="2026-12-01T00:00:00Z")]})
    assert w.runnable_issues("acme/analytics") == []
    fake.set(pr_feedback={"inline": [feedback(body="Use the new parser.")]})
    assert w.runnable_issues("acme/analytics") == [12]


def test_feedback_read_failure_leaves_the_issue_queued(fake, monkeypatch):
    waiting(fake)

    def failed(*args):
        raise w.ToolError("PR feedback unavailable")

    monkeypatch.setattr(w, "issue_pr_feedback", failed)
    assert fake.run("run", "acme/analytics#12") == 1
    assert fake.labels == {"workshop:queued"}


def test_reply_destination_tracks_edits_and_inline_parent():
    pr = {"number": 100, "feedback": [feedback(kind="inline", id=22, in_reply_to_id=21)]}
    record = {"finished": "2026-01-01T00:00:00Z"}
    assert w.reply_destination(pr, record, False, 0) == (100, 21)
    assert w.reply_destination(pr, record, True, 0) is None
    record["pr_feedback"] = w.pr_feedback_record(pr)
    assert w.reply_destination(pr, record, False, 0) is None
    assert w.reply_destination(pr, record, False, 1) == (100, None)
    pr["feedback"][0]["body"] = "Edited question"
    assert w.reply_destination(pr, record, False, 0) == (100, 21)
    pr["feedback"].append(feedback(kind="comment", id=23))
    assert w.reply_destination(pr, record, False, 0) == (100, None)
