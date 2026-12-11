"""A fake `gh`, `git` and agent, sharing the JSON state file named by FAKE_STATE.

Usage: fake.py gh|git|agent ARGS...
"""

import base64
import json
import os
import re
import sys
import time
import urllib.parse

STATE = os.environ["FAKE_STATE"]
BRANCH = "workshop/issue-12"  # the tests always work acme/analytics#12


def load():
    with open(STATE) as f:
        return json.load(f)


def save(state):
    with open(STATE, "w") as f:
        json.dump(state, f)


def branch_files(state):
    """The default branch's files, each path with its content and git mode, as GitHub lists them."""
    executable = state.get("default_branch_executables", [])
    return {
        **{
            path: (text, "100755" if path in executable else "100644")
            for path, text in state.get("default_branch_files", {}).items()
        },
        **{path: (target, "120000") for path, target in state.get("default_branch_links", {}).items()},
    }


def flag(args, name):
    return args[args.index(name) + 1] if name in args else None


def gh(state, args):
    issue = state["issue"]
    command = args[:2]
    for name, working in state.get(
        "failing", {}
    ).items():  # {"issue edit": 1}: all but the first such call fail
        made = sum(call[0] == "gh" and name in (call[1], " ".join(call[1:3])) for call in state["calls"])
        if name in (args[0], " ".join(command)) and made > working:
            return f"gh: {name} failed (HTTP 500)"
    if command == ["auth", "status"]:
        return 0 if state.get("gh_auth_ok", True) else 1
    elif args[0] == "api" and flag(args, "--method") == "POST" and "/comments" in args[3]:
        endpoint = args[3]
        body = json.load(sys.stdin)["body"]
        url = "https://github.com/acme/analytics/pull/100#issuecomment-999"
        state.setdefault("pr_replies", []).append({"endpoint": endpoint, "body": body})
        print(json.dumps({"html_url": url}))
    elif args[0] == "api" and "/issues?" in args[-1]:  # api repos/<repo>/issues?state=<state>&...
        wanted = re.search(r"state=(\w+)", args[-1])[1]
        sys.stdout.write(
            json.dumps([item for item in state.get("repo_issues", []) if item["state"] == wanted])
        )
    elif args[0] == "api" and "/actions/runs/" in args[-1] and args[-1].endswith("/jobs"):
        rounds = state["checks"]
        checks = rounds[min(max(state["pushes"] - 1, 0), len(rounds) - 1)]
        print(
            json.dumps(
                [
                    {
                        "jobs": [
                            {
                                "id": index,
                                "name": name,
                                "conclusion": "failure" if bucket == "fail" else "success",
                            }
                            for index, (name, bucket) in enumerate(checks.items(), 1)
                        ]
                    }
                ]
            )
        )
    elif args[0] == "api" and args[-1] == "repos/acme/analytics/issues/12":
        print(
            json.dumps(
                {
                    "title": issue.get("title", "Add new_field"),
                    "body": issue.get("body", "Add new_field to orders."),
                    "author_association": issue.get("author_association", "OWNER"),
                }
            )
        )
    elif args[0] == "api" and args[-1] == "repos/acme/analytics/issues/12/comments?per_page=100":
        comments = [
            {
                "body": comment["body"],
                "author_association": comment.get("authorAssociation", "OWNER"),
                "user": {"login": comment.get("login", "owner")},
            }
            for comment in issue["comments"]
        ]
        print(json.dumps([comments[:1], comments[1:]]))  # --slurp: one list per page
    elif args[0] == "api" and (
        found := re.fullmatch(
            r"repos/acme/analytics/(issues|pulls)/(\d+)/(comments|reviews)\?per_page=100", args[-1]
        )
    ):
        key = "comment" if found[1] == "issues" else "review" if found[3] == "reviews" else "inline"
        items = state.get("pr_feedback", {}).get(key, [])
        print(json.dumps([items[:1], items[1:]]))
    elif args[0] == "api" and (
        found := re.fullmatch(r"repos/acme/analytics/git/(trees|blobs)/(\w+)(\?recursive=1)?", args[-1])
    ):
        kind, path = (
            found[1],
            bytes.fromhex(found[2]).decode(),
        )  # the fake's sha of a folder or file is its path
        files = branch_files(state)
        if kind == "blobs":
            print(
                json.dumps(
                    {"content": base64.b64encode(files[path][0].encode()).decode(), "encoding": "base64"}
                )
            )
            return 0
        entries = [
            {"path": name.removeprefix(f"{path}/"), "mode": mode, "type": "blob", "sha": name.encode().hex()}
            for name, (_, mode) in files.items()
            if name.startswith(f"{path}/")
        ]
        print(json.dumps({"tree": entries, "truncated": state.get("tree_truncated", False)}))
    elif (
        args[0] == "api"
    ):  # api [-H <accept>] repos/<repo>/contents/<path>?ref=<commit>: a file as GitHub has it, or a folder's listing
        path, commit = re.fullmatch(r"repos/acme/analytics/contents/(.*)\?ref=(.+)", args[-1]).groups()
        path = urllib.parse.unquote(path)
        if commit != state["default_commit"]:
            return "gh: Not Found (HTTP 404)"
        files = branch_files(state)
        if path in state.get("default_branch_files", {}):
            sys.stdout.write(files[path][0])
            return 0
        children = {
            name.removeprefix(f"{path}/").split("/")[0]: name.removeprefix(f"{path}/").count("/") > 0
            for name in files
            if name.startswith(f"{path}/")
        }
        if not children:
            return "gh: Not Found (HTTP 404)"
        listing = [
            {"name": child, "type": "dir" if folder else "file", "sha": f"{path}/{child}".encode().hex()}
            for child, folder in children.items()
        ]
        print(json.dumps(listing))
    elif command == ["repo", "clone"]:
        os.makedirs(os.path.join(args[3], ".git"))
    elif command == ["label", "create"]:
        if args[2] not in state["labels"]:
            state["labels"].append(args[2])
    elif command == ["issue", "view"]:
        everything = {
            "state": issue["state"],
            "labels": [{"name": name} for name in issue["labels"]],
            "comments": issue["comments"],
        }
        print(json.dumps({field: everything[field] for field in flag(args, "--json").split(",")}))
    elif command == ["issue", "edit"]:
        for arg in args:
            if arg.startswith("--add-label="):
                issue["labels"].append(arg.split("=", 1)[1])
            elif arg.startswith("--remove-label="):
                issue["labels"].remove(arg.split("=", 1)[1])
    elif command == ["issue", "comment"]:
        body = sys.stdin.read() if flag(args, "--body-file") == "-" else flag(args, "--body")
        issue["comments"].append(
            {
                "id": f"IC_{len(issue['comments'])}",
                "body": body,
                "authorAssociation": "OWNER",
                "viewerDidAuthor": True,
            }
        )
    elif command == ["issue", "list"]:  # the one issue, if it has the label and the state
        listed = flag(args, "--label") in issue["labels"] and flag(args, "--state") in (
            "all",
            issue["state"].lower(),
        )
        print(json.dumps([{"number": 12, "comments": issue["comments"]}] if listed else []))
    elif command == ["pr", "create"]:
        number = 100 + len(state["prs"])
        state["prs"].append(
            {
                "number": number,
                "url": f"https://github.com/acme/analytics/pull/{number}",
                "head": flag(args, "--head"),
                "title": flag(args, "--title"),
            }
        )
    elif command == ["pr", "view"]:  # the head is the last commit pushed unless a test says otherwise
        pr = next(pr for pr in state["prs"] if pr["url"] == args[2] or str(pr["number"]) == args[2])
        head = pr.get("head_oid", f"{state['pushed_commits']:040x}")
        rounds = state["checks"]
        checks = rounds[min(max(state["pushes"] - 1, 0), len(rounds) - 1)] if rounds else {}
        conclusions = {"pass": "SUCCESS", "fail": "FAILURE", "cancel": "CANCELLED", "skipping": "SKIPPED"}
        rollup = [
            {
                "name": name,
                "status": "IN_PROGRESS" if bucket == "pending" else "COMPLETED",
                "conclusion": conclusions.get(bucket),
                "detailsUrl": "https://github.com/acme/analytics/actions/runs/555/job/1",
            }
            for name, bucket in checks.items()
        ]
        info = {"state": pr.get("state", "OPEN"), "headRefOid": head, "statusCheckRollup": rollup}
        print(json.dumps({key: info[key] for key in flag(args, "--json").split(",")}))
    elif command == ["pr", "edit"]:
        next(pr for pr in state["prs"] if pr["number"] == int(args[2]))["title"] = flag(args, "--title")
    elif command == ["pr", "list"]:
        print(
            json.dumps(
                [
                    {"number": pr["number"], "url": pr["url"], "isCrossRepository": pr.get("fork", False)}
                    for pr in state["prs"]
                    if pr["head"] == flag(args, "--head") and pr.get("state", "OPEN") == "OPEN"
                ]
            )
        )
    elif command == ["run", "view"]:
        sys.stdout.write(state["run_logs"].get(args[2], ""))
    else:
        return f"fake gh: unsupported: {args}"
    return 0


def git(state, args):
    if args[0] == "-C":
        args = args[2:]
    if args[:1] == ["ls-remote"]:  # ls-remote --symref origin HEAD: the default branch as GitHub has it
        print(f"ref: refs/heads/main\tHEAD\n{state['default_commit']}\tHEAD")
    elif args[:1] == ["rev-parse"]:
        if args[-1].startswith("refs/heads/"):  # the commit the tool pushes
            print(f"{state['commits']:040x}")
            return 0
        return 0 if args[-1].removeprefix("origin/") in state["remote_branches"] else 1
    elif args[:2] == ["worktree", "add"]:
        if "-b" in args:
            branch, path = args[args.index("-b") + 1], args[args.index("-b") + 2]
        else:
            path, branch = args[2], args[3]
            if branch not in state["local_branches"] + state["remote_branches"]:
                return f"fatal: invalid reference: {branch}"
        os.makedirs(path)
        open(os.path.join(path, ".git"), "w").close()
        state["local_branches"].append(branch)
    elif args[:1] == ["rev-list"]:  # rev-list --count <default commit>..refs/heads/<branch>
        print(state["commits"])
    elif args[:1] == ["push"]:  # a push with no new commits starts no checks
        if state["commits"] > state["pushed_commits"]:
            state["pushes"] += 1
            state["pushed_commits"] = state["commits"]
        state["remote_branches"].append(args[-1].removeprefix("refs/heads/"))
    return 0


def agent(state):
    """Record the prompt, read the skills it lists, then commit or leave handoff files as state["agent_mode"] says.

    It reads each listed SKILL.md whose folder is in state["read"], or all of them if that is not set, and then each
    path in state["extra_reads"].
    """
    prompt = sys.stdin.read()
    with open(os.environ["CLAUDE_ENV_FILE"]) as f:
        env_file = f.read()
    state["agent_runs"].append(
        {
            "prompt": prompt,
            "cwd": os.getcwd(),
            "env": sorted(os.environ),
            "env_file": env_file,
            "otel_resource": os.environ.get("OTEL_RESOURCE_ATTRIBUTES"),
        }
    )
    handoff = re.search(r"^Handoff directory: (.+)$", prompt, re.M)[1]

    def leave(name, text):
        with open(os.path.join(handoff, name), "w") as f:
            f.write(text)

    mode = state["agent_mode"]
    print(f"fake agent: {mode}", flush=True)
    listed = re.findall(r"(\S+/SKILL\.md)$", prompt, re.M)
    reads = [
        path
        for path in listed
        if "read" not in state or os.path.basename(os.path.dirname(path)) in state["read"]
    ]
    for event in (
        {"type": "system", "subtype": "init", "model": "fake-model", "claude_code_version": "0.0.1"},
        *(
            {
                "type": "assistant",
                "message": {"content": [{"type": "tool_use", "name": "Read", "input": {"file_path": path}}]},
            }
            for path in reads + state.get("extra_reads", [])
        ),
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash"}]}},
        {
            "type": "result",
            "num_turns": 3,
            "total_cost_usd": 0.25,
            "usage": {"output_tokens": 100},
        },
    ):
        print(json.dumps(event), flush=True)
    if mode == "pr":
        state["commits"] += 1
        if "has failing checks" not in prompt:
            leave("pull-request.md", state.get("pull_request", "Add new_field\n\nCloses #12\n"))
            leave("comment.md", "Run `select new_field from orders`.\n")
    elif mode == "question":
        leave("question.md", state.get("question", "Which one?\n"))
    elif mode == "link":  # point the handoff at a file the agent could not read
        os.symlink(STATE, os.path.join(handoff, "question.md"))
    elif mode == "silent":
        for i in range(60):
            print(f"thinking line {i}")
    elif mode == "sleep":
        time.sleep(60)
    save(state)
    return 0


def main(tool, args):
    state = load()
    if tool == "agent":
        return agent(state)
    state["calls"].append([tool, *args])
    status = {"gh": gh, "git": git}[tool](state, args)
    save(state)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2:]))
