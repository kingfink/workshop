# workshop

> This project is experimental.

`workshop` is a command-line tool that uses a coding agent to turn GitHub issues into pull requests and prepare existing PRs for review. It stops when checks pass or a person is needed, and never merges.

It also inspects configured jobs and reports whether their failures need action. Inspections publish nothing and make no repairs.

It is for routine changes with obvious, verifiable solutions, such as adding a field or bringing docs up to date, so people can spend their time on harder work. Inspired by [Gumloop's Software Factory](https://www.gumloop.com/engineering/software-factory).

## Vocabulary

| Term | Meaning |
|---|---|
| Skill | Instructions for one kind of agent work, defined by a `SKILL.md` file, such as `add-fields` or `assess-failure`. |
| Owner | The person who queues issues, answers questions and reviews pull requests. |
| Target repo | The repository being changed. |

## Requirements

- Python 3.11 or later.
- `git` and the GitHub CLI, authenticated (`gh auth login`, then `gh auth setup-git`).
- Claude Code, logged in, where its [sandbox](https://code.claude.com/docs/en/sandboxing) can run. That page lists the platforms it supports and what each needs.
- [GitHub's MCP server](https://github.com/github/github-mcp-server) as `github-mcp-server` on the `PATH`.
- For `eval` and development, [uv](https://docs.astral.sh/uv/).
- For `--modal` and unattended runs, a [Modal](https://modal.com) account. uv installs its client.

## Commands

```bash
./workshop.py init <owner>/<repo>
```

```bash
./workshop.py run <owner>/<repo>
```

```bash
./workshop.py prepare <owner>/<repo>
```

```bash
./workshop.py score <owner>/<repo>
```

```bash
./workshop.py inspect <owner>/<repo>
```

```bash
./workshop.py eval --skill add-fields
```

`init` creates the labels below in a target repo. It is safe to rerun.

### run

`run` works each issue in the repo that is ready, oldest first: every open issue labelled `workshop:queued`, and every one labelled `workshop:waiting` with a new issue comment or feedback on its open `workshop/issue-<number>` PR from someone with push access. PR conversation comments, submitted reviews and inline comments all count; pending reviews and bot comments do not. To continue after a question, reply on the issue or its PR and run it again. The agent receives the PR feedback and continues on the same branch. The run summary records which PR feedback it read and the issue's last comment when the agent started, so unchanged feedback does not repeat a run, and feedback or an issue comment added during a run remains ready for the next one. If a job stops with an error, its issue is queued again, the others still run, and `run` exits 1.

`run '<owner>/<repo>#<issue>'` works that one issue, which must be open and labelled `workshop:queued` or `workshop:waiting`.

When checks fail, each repair attempt receives the complete failed-job logs as read-only files, with their paths in the prompt. The files are kept beside the run's agent log in a `<run>.checks/` directory, separated by attempt. Missing logs are reported explicitly. On Modal, the evidence files are copied into the Sandbox at those same paths.

When an issue already has an open job PR, its first agent invocation also receives the current check results and complete logs for any failed jobs. Workshop checks that this evidence belongs to the checked-out PR commit before starting the agent. If the GitHub token cannot read the PR's checks, the agent is told so instead.

It clones the issue's repo under `~/.workshop/` and works there, so it can be run from any directory.

If the target repo's default branch has `.workshop/repos.toml`, the agent can also read, but not write, the default branch of each repository it lists:

```toml
read = ["acme/web", "acme/ingest"]
```

The tool fetches each one's default branch and gives the agent a read-only copy, named with its path and commit in the prompt. If a listed repository can't be fetched, the job stops with an error naming it, rather than running without it. A listed repo's own `AGENTS.md` and skills are just files to read; they are not offered as job skills, and a rerun copies the listed repo's current default branch.

Unless `--skills` names them, the agent chooses its job skills. Its prompt gives every job skill's name, description and path, the target repo's own included, and it chooses by the kind of work the issue asks for, or `other` if no skill is for it. The skill's own scope rules then decide whether the job goes ahead or asks. The run's comment names the job skills the agent read, or `none`.

The agent runs at `medium` effort. Each invocation's prompt includes its deadline, set by `--agent-timeout`.

| Option | Default | |
|---|---|---|
| `--skills` | the agent chooses | For one issue. Comma-separated. The `workshop` skill is always included. A target repo's own skill in `.agents/skills/<name>/` or `.claude/skills/<name>/`, on its default branch, replaces workshop's skill of that name, chosen or named, except `workshop`; the `.agents` copy wins if both exist. A copy that `gh skill` installed from workshop's own repository is ignored, so workshop's skills always run as this repository has them. To use them in Claude Code or Codex directly, install them at user scope: `gh skill install <this repo> --all --scope user`. |
| `--max-fix-attempts` | `2` | How many times the agent is sent back to fix failing checks. |
| `--agent-timeout` | `900` | Seconds per agent run. |
| `--checks-timeout` | `300` | Seconds to wait for checks, each round. |
| `--budget` | `10` | API-equivalent dollars for the agent in each issue's run, fix attempts included. Each agent run may spend what is left, and stops at the end of the turn that goes over it, so the total can go slightly over. A run that spends it escalates. An agent run that times out reports no cost, so it is not counted. |
| `--modal` | off | Run the agent in a Modal Sandbox. See [Unattended runs on Modal](#unattended-runs-on-modal). |

Before editing, every job's agent decides what done is and finds a check that shows it, such as a test, a query or a command, that fails on the default branch. If there is none, it asks. The pull request gives the check's failing result before the change and its passing result after.

| Job skill | For an issue that asks to |
|---|---|
| `add-fields` | Add fields that are already in loaded source tables to the models and semantic layer. |
| `remove-fields` | Remove fields from the models and semantic layer. |
| `add-source` | Ingest a new source or resource in an existing ingestion project. |
| `update-docs` | Bring the docs up to date with the work finished in a time window. |
| `other` | Make any other change that a test, build, query or command can show is done. Its pull request names the kind of work, such as `Kind: rename field`. |

### prepare

`prepare <owner>/<repo>` reviews open PRs from people with push access and Dependabot, with head branches in the target repo. It skips drafts unless `--include-drafts` is given. `prepare '<owner>/<repo>#<pr>'` selects one PR and permits a draft. Both forms skip PRs labeled `workshop:ignore` and branches that are the repo's default, start with `workshop/`, or are the head or base of another open PR. No queue label is needed.

The tool assesses the whole batch first, then prepares PRs one at a time, oldest first. It groups shared blockers, such as missing CI credentials, in one report. It checks intended behavior and trusted review feedback, merges the base when making a repair or resolving a conflict, and verifies GitHub checks. Clean PRs get no commits. When GitHub reports a branch is out of date, the report asks the owner to update it.

The [`prepare-pr` skill](skills/prepare-pr/SKILL.md) handles preparation, including compatibility and lockfile checks when dependencies change. A target repo can replace it with its own `.agents/skills/prepare-pr/` or `.claude/skills/prepare-pr/` on its default branch.

If the PR's commits, base, eligibility, title, description or trusted feedback change outside this run, preparation stops for that PR. Rerun to reassess it. Pushes refuse concurrent branch changes; only one `prepare` run per repo can run on a machine.

| Option | Default | Meaning |
|---|---|---|
| `--include-drafts` | off | Include drafts in a batch. Explicit PR selection also permits a draft. |
| `--budget` | `10` | API-equivalent agent dollars per PR, including fix attempts. |
| `--assessment-budget` | `5` | API-equivalent agent dollars for the batch assessment. |
| `--max-fix-attempts` | `2` | Repair attempts after failing GitHub checks. |
| `--agent-timeout` | `900` | Seconds per agent invocation. |
| `--checks-timeout` | `300` | Seconds to wait for checks in each round. |

The batch allowance is the assessment budget plus a per-PR budget for each selected PR. Accounting has the same limits as [`run`](#run).

Each PR gets a result: `ready`, `blocked`, `needs-info` or `error`. `ready` requires a completed agent review and passing GitHub checks at the recorded commits; it does not prove every intended check ran. No checks, only skipped checks or an unfinished wait leave the PR blocked.

Individual failures do not stop the batch. The command exits `1` if any PR errors, `2` if any remains blocked or needs a decision, and `0` otherwise, including when none qualify.

Results update the tool's own comment on each PR. Reruns reassess the current commits and feedback. The full report and agent logs stay under `~/.workshop/logs/`; `score` covers issue runs only. Complete failed-job logs are saved in the batch's `logs/` directory, with their paths in `evidence.json`, for the assessment and repair agents to read.

### score

`score` reads the run records in the tool's own comments on a target repo's issues, and shows for each skill how its jobs ended: merged as-is (at the commit the tool last pushed), merged after changes, closed unmerged, open or escalated, with the runs, questions, fix attempts and cost, in all and per merged PR. A job whose pull request names its kind of work gets a row per kind, such as `other: rename field`, so you can see which kinds recur and how they end. `--since 2026-10-01` counts only runs from that date on.

### inspect

`inspect` checks configured jobs and reports whether action is needed. It reads `.workshop/inspect.toml` and repository context from the target repo's default branch. [Modal setup and collection details](docs/modal-inspection.md) describe the supported source.

```bash
./workshop.py inspect <owner>/<repo>
```

`--since 24h` is optional: the default is the last 24 hours. Positive durations in minutes, hours or days are accepted, up to `7d`. Modal keeps call history longer than logs, so failures older than its log retention are reported as coverage gaps; see [Limits and coverage](docs/modal-inspection.md#limits-and-coverage).

Reported states determine whether failures occurred. When they did, `assess-failure` uses the logs and repository context to decide whether work remains. A later successful run alone does not establish recovery.

| Result | Exit code | Meaning |
|---|---|---|
| OK | `0` | No failures or coverage gaps were reported. No agent was needed. |
| OK after review | `0` | The agent found recovery with no outstanding action. |
| Action required | `2` | The report gives the next step and how to verify it. |
| Unable to assess | `1` | Evidence is missing or inconclusive, or the inspection could not finish. |

Missing or incomplete evidence prevents an OK result. This checks observed runs; missed schedules and data freshness are outside its scope.

The terminal shows the outcome, a short summary and the next step. The full report, evidence and agent log are saved under `~/.workshop/logs/<repo>-inspect/<run>/`; `--verbose` also prints the full report. Inspections make no changes to services or GitHub and do not appear in `score`.

Use `--config PATH` to try a local configuration; repository context still comes from the default branch. `--agent-timeout` sets the assessment limit in seconds and defaults to `300`.

`--issue` also proposes an issue when the result is Action required. The agent matches one of the repo's open or recently closed issues, or drafts a new one, and the terminal links to it or to GitHub's new-issue form filled in, for you to review and submit. Before offering a new issue, the tool flags any number, identifier or log excerpt that isn't in the repository, its issues or the run metadata. Inspect still writes nothing to GitHub.

### eval

`eval` runs the agent on each case in `evals/cases/` against a small test project in `evals/fixtures/`, without GitHub, and grades what it did. It publishes nothing, and prints a table of results.

A case is an issue, an inspection or a preparation. Each names its skills, a fixture and its input, such as an issue, logs or a pull request, and the end it expects: a question, a pull request or an assessment's status. It passes if the agent reaches that end and the rest of the case holds:

- `unchanged`: the agent changed no files. Inspection cases always require it.
- `checks`: commands the fixture provides, each run against a fresh clone of only what the agent committed, and each of which must pass. A clone with a committed symbolic link fails before any check runs. If a check of an issue case fails with a log, such as a failed build's, the agent gets the log and a fix attempt.
- `criterion`: a small model judges that the question, pull request or report meets it.

A fixture is a `repo/`, the target repo, and an optional `fixture.py`, which sets up each run and provides its checks. The checks run outside the agent's sandbox, so they run no code the agent wrote, except that the dbt fixture builds the agent's SQL and YAML in DuckDB with no file or network access. Its check passes if only SQL and YAML under `models/` changed, the project builds, the complete outputs and tests are preserved outside the case's permitted column changes, and the case's queries return its rows. The other fixtures' checks read the committed files without running them.

Each issue case gives the agent every job skill, as `run` does without `--skills`, and fails unless the agent read the case's skill. A case with `skills_only = true` gives only its own skills, to test a scope rule the agent would not reach from the full list. Inspection and preparation cases make no calls to external services for evidence.

Evals are not part of CI, because each run costs real money. Run them when you change a skill or the prompt.

| Option | Default | |
|---|---|---|
| `--skill` | all | Only the cases for this skill. |
| `--case` | all | Only the named cases, by case file name without `.toml`, such as `add-fields-plan-tier`. Repeat it or separate names with commas. |
| `--changed` | off | Only cases whose inputs differ from the branch point with `origin/HEAD`, including uncommitted and new files. Inputs are the case, fixture and skills; issue cases also use `workshop`. A change to any `workshop*.py` module selects every case. |
| `--runs` | `1` | Runs of each case. |
| `--budget` | `5` | API-equivalent dollars for all the runs. Each run may spend an equal share of what is left, and stops at the end of the turn that goes over it, so the total can go slightly over. |
| `--max-fix-attempts` | `1` | How many times the agent is sent back to fix a failing check. |
| `--agent-timeout` | `900` | Seconds per agent run. |

`--skill`, `--case` and `--changed` combine: a case runs if it meets each one given.

Each run's record goes in `~/.workshop/logs/evals.jsonl`, and its files in `~/.workshop/evals/runs/`.

## Unattended runs on Modal

`workshop_modal.py` runs `run <owner>/<repo> --modal` every hour on [Modal](https://modal.com) for each repo you configure, one run at a time, and sooner when a [GitHub webhook](#starting-runs-from-github) reports a comment, review or label. It works only the issues you labelled, as `run` does.

The tool runs in a Modal function with your GitHub token. It does every clone, push and comment. The agent runs in a separate Modal Sandbox, with the same skills, prompt and Claude Code sandbox settings as on your machine. The differences:

- The working copy goes into the Sandbox as a git bundle, and the job branch's commits come back the same way. The token stays with the tool.
- The read-only copies listed in `.workshop/repos.toml` go into the Sandbox at the paths named in the prompt, without their git history or credentials.
- The agent has no GitHub tools. The tool puts the issue, its comments and its open PR's comments and reviews in the prompt, and keeps only what people with push access wrote. `update-docs`, which reads other issues and pull requests, needs to run on your machine.
- If the default branch has `.workshop/setup.sh`, it runs in that commit's files, with the network open, while the Sandbox's image is built. Install the tools that jobs need there, somewhere on the image's `PATH` such as `/usr/local/bin`. It runs at the worktree's path, which names the issue, so each issue builds its own image. Fix attempts reuse it.
- Commands get no files from your machine, so the target repo's file-based credentials, such as a dbt profile under `allowRead`, aren't there. Its Modal secret, below, takes their place.
- Changes the agent didn't commit stay in the Sandbox, which is deleted when each agent run ends.
- The Sandbox can reach Anthropic's API, the PostHog host if you set one, and the target repo's `sandbox.network.allowedDomains`.
- If a Modal secret named `workshop-<owner>--<repo>` in lowercase, such as `workshop-acme--analytics`, exists, its values reach the agent's commands. That is where the target repo's own credentials go.
- Transcripts, per-issue `runs.jsonl`, and per-batch `batches.jsonl` go on the Modal volume `workshop-logs`. The clones and worktrees last only for the run.

To set it up:

1. Create a fine-grained GitHub token for the target repos. Give it read and write access to contents, issues and pull requests, and read access to actions and commit statuses. Add write access to workflows if jobs may change `.github/workflows/`.
2. Run `claude setup-token` for a Claude login that lasts a year.
3. Create a Modal secret named `workshop` holding `GH_TOKEN`, `CLAUDE_CODE_OAUTH_TOKEN` and `WORKSHOP_REPOS`, a comma-separated list such as `acme/analytics,acme/web`. To send traces to PostHog, add `WORKSHOP_POSTHOG_TOKEN` and `WORKSHOP_POSTHOG_HOST`.
4. Log in to Modal with `uv run modal setup`, then deploy with `uv run modal deploy workshop_modal.py`. Run it once now with `uv run modal run workshop_modal.py::work_queue`.

The GitHub Actions workflow deploys to the Modal environment `workshop` after tests pass on a push to `master`, including a merged PR. Create a GitHub environment named `modal`, allow only the `master` branch to deploy to it, and store `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET` there for the intended Modal workspace. On plans that support service users, grant the deployment user Contributor access only to `workshop`. The runtime `workshop` secret stays in Modal. Deployments run one at a time, skip commits that are no longer the tip of `master`, and use the commit SHA as their deployment tag. PR checks never deploy.

Fine-grained personal tokens cannot read private repositories' CI checks. For those PRs, Workshop records CI as unverified, comments that the checks need your review on GitHub, and leaves the issue waiting. It does not attempt CI repairs or retry the issue until you reply or queue it again. Public repositories keep the normal check and repair flow.

When GitHub answers a read with a server error (HTTP 5xx), Workshop reads again after 5 and then 30 seconds before failing the run. Writes, such as comments, are not retried, since one that got a server error may still have landed.

### Starting runs from GitHub

A GitHub webhook starts a repo's run as soon as an issue may be ready, rather than at the next hour. The deploy includes a `webhook` endpoint. For a repo in `WORKSHOP_REPOS`, it starts that repo's run when someone with push access comments on an issue or PR, submits a review or leaves an inline comment, or when an issue is labelled `workshop:queued`. Runs still go one at a time and work only what is ready, so a repeated event starts a run that finds nothing to do. The hourly schedule stays, as GitHub does not deliver a failed event again.

After an error, the tool labels the issue `workshop:queued` again, and with your token GitHub reports that as your change. So a label starts a run at most once an hour for each issue: a failing issue is retried hourly, as before, and a label you add within the hour waits for the schedule. The time of each is kept in the Modal Dict `workshop-label-runs`; if it is lost, an issue can be retried once more.

To set it up:

1. Make a random secret, for example with `openssl rand -hex 32`, and create a Modal secret named `workshop-webhook` holding it as `WORKSHOP_WEBHOOK_SECRET`. The endpoint gets only this secret. Create it before deploying: a deploy fails without it.
2. Deploy, and copy the `webhook` URL that `modal deploy` prints.
3. In each target repo's settings, add a webhook with that URL, content type `application/json`, the secret, and these events: Issues, Issue comments, Pull request reviews and Pull request review comments.

The webhook's Recent Deliveries on GitHub show each response: 202 started a run, 204 ignored the event, and 401 means the secrets differ.

### Monitoring the schedule

Enable deployed-function alerts and failure digests in Modal's notification settings, and unmute the environment containing Workshop. Modal's workspace OpenTelemetry integration exports infrastructure telemetry separately from Claude's telemetry; configure `WORKSHOP_POSTHOG_TOKEN` and `WORKSHOP_POSTHOG_HOST` in the runtime secret for the latter.

For missed or hung runs, create a dedicated Healthchecks check with cron `0 * * * *` in UTC. Set its grace period above the function's six-hour timeout, for example six hours and fifteen minutes; this also delays missing-run alerts, but avoids flagging a healthy long batch. Enable the check's notification integration and add its ping URL as `HEALTHCHECKS_PING_URL` in the Modal `workshop` secret. Redeploy after changing runtime secrets.

Each batch, scheduled or started by the webhook, sends start, success, or failure pings, correlated by a batch ID. Pings carry no job data. A monitoring outage is logged without the ping URL and does not stop issue processing. Errors, interruptions, and log-save failures fail the Modal call and send a failure ping; a hard timeout or process loss is detected by the check's grace period.

Batch start and end records appear in Modal logs and `batches.jsonl`, with the batch ID, Modal call ID, deployed commit, duration, failed repos, issue outcomes, PR count, and unverified-CI count. Job pointers identify the detailed issue records. A successful batch means the runner finished: `needs-info` and `escalated` outcomes still need the owner's attention and remain visible in the summary. PR counts include both newly opened and updated PRs.

`uv run ./workshop.py run '<owner>/<repo>#<issue>' --modal` runs one job from your machine with the agent on Modal. It needs `CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY` in your environment.

## Development

Install the development tools with `uv sync --locked`. Their versions are recorded in `uv.lock`. Ruff formats Python code, sorts imports and checks for common mistakes.

```bash
uv run ruff check --fix .
uv run ruff format .
uv run python -m pytest -q
```

CI runs the tests and checks lint and formatting without changing files. The eval fixture repositories have their own configuration and are excluded from Ruff.

With Claude Code installed and logged in, run `WORKSHOP_TEST_CLAUDE=1 uv run pytest tests/test_inspect_permissions.py` to check actual `Read`, `Grep` and `Glob` permissions against harmless files inside and outside the allowed paths. This opt-in test uses the hosted agent and is skipped by default and when `claude` is unavailable; it is separate from the skill evals.

## Security

- The agent holds no GitHub credentials. It reads GitHub through GitHub's MCP server, read-only and in lockdown mode, which in a public repo hides what people without push access wrote. The tool does every write: it posts the agent's question, or pushes the job branch and opens the pull request.
- That server runs with your `gh` token, so the agent can read the issues and pull requests of every repository the token can, not only the target repo's.
- For `prepare`, the tool supplies diffs, checks and failed logs. Only PRs from people with push access or the GitHub Dependabot account supply a diff. Titles, descriptions and feedback come from people with push access. The agent has no GitHub tools.
- The tool posts what the agent wrote as you: its question, the pull request's title and body, and its closing comment. Anything the agent can read could end up there. A repository listed in `.workshop/repos.toml` can be private while the target repo is public; the tool still posts the agent's questions and pull requests, unreviewed, in the target repo.
- In `run` and the repair phase of `prepare`, the agent's commands run without prompts, always in Claude Code's sandbox: they can write only to the job's worktree, read nothing else in your home directory, and reach no network host. In `inspect` and batch preparation assessment, the agent has file-reading tools and can write only its assessment in the handoff directory; it has no shell. With `inspect --issue`, the tool fetches the target repo's issues for it and keeps only those written by people with push access.
- A target repo lets its tools reach more with `sandbox.network.allowedDomains`, `sandbox.filesystem.allowRead` and `sandbox.filesystem.allowWrite` in its `.claude/settings.json` on the default branch. Its `permissions.deny` and `permissions.ask` rules apply too.
- The agent gets only a few variables from the shell `run` starts in, such as `PATH` and `HOME`, so none of that shell's secrets. Variables the target repo's tools need go in the `env` key of the same file, and reach only the agent's commands.
- Those tools use whatever credentials they can read, such as a warehouse login. Give those only the access jobs need, such as no writes to production.
- With PostHog set up (see [run records](#run-records)), Claude Code sends that project the agent's token counts, cost, timing and tool names, the program a command ran if it is a common one such as `git`, the session ID, the Claude account's email, and the job's repo and issue number. It sends no prompts, responses, command lines, file paths or tool output: the tool turns on none of Claude Code's flags that add them, and the agent gets none from your shell. The project token reaches Claude Code but not the agent's commands.
- With `--modal`, Claude Code runs in a Modal Sandbox under Modal's VM runtime, because its sandbox cannot run under gVisor, Modal's default. The Sandbox gets the commits, the skills, the listed repository copies and the handoff directory, but no GitHub token. The Claude login reaches only the `claude` process, and Claude Code's sandbox hides it from commands, as on your machine. Commands can read the target repo's own Modal secret.
- The pull request's checks run the agent's code outside the sandbox, with the secrets and network access the target repo's CI gives a branch of the same repo. The tool sends the logs of failed runs back to the agent.

## Run records

The agent's log streams to `~/.workshop/logs/` and stays there: it can hold anything a command printed.

Each issue run also records its outcome, the skills it used with a hash of each, the pull request and the commit the tool last pushed, its time in the agent and waiting for checks, and the agent's model, turns, tokens, cost and tool calls. The record goes in `~/.workshop/logs/runs.jsonl` and, hidden, in the run's comment on the issue. The comment shows the agent time and cost and, for a pull request, the GitHub checks' status at the commit the tool pushed: `passed` if they finished with a success and no failure, otherwise `failed` or `unverified`.

Costs are API-equivalent: what the tokens would cost at API prices, whether or not Claude Code is logged in with a subscription.

To follow the agent in PostHog too, set `WORKSHOP_POSTHOG_TOKEN` to a PostHog project token and `WORKSHOP_POSTHOG_HOST` to its host, such as `https://us.i.posthog.com`. Every agent run then exports Claude Code's metrics, events and traces to that project; [security](#security) says what they hold. Without both variables, nothing is exported.

## Labels

An issue has one of these workflow labels at a time.

| Label | Meaning |
|---|---|
| `workshop:queued` | Ready for a run. Applied by the owner. |
| `workshop:working` | A run is in progress. |
| `workshop:waiting` | Waiting for the owner. The latest workshop comment says why. An issue comment or new feedback on its open PR from someone with push access readies it for the next run. |

A run that is killed before it can clean up, such as by a power cut, leaves the issue labelled `workshop:working`. Replace that label with `workshop:queued` to run it again.

`init` also creates `workshop:ignore`, which excludes a PR from `prepare`. It is independent of the issue workflow labels.

## Roadmap ideas

### Answer outcome

Let a job end in a comment on the issue with no pull request, beside a question and a pull request. The agent leaves the answer in the handoff directory and the tool posts it. Reports, surveys and questions need this.

### Triage and follow-up issues

Review issues, and flag missing information, prerequisites or work to split into separate issues. The owner still chooses which issues to queue.

At the end of a job, let the agent hand off follow-up work for workshop to create as linked issues in the same or another relevant repository. Include the reason, a way to verify completion, suggested skills and any dependency on the original change. Reuse existing issues on reruns, and send follow-ups through triage before the owner queues them. Follow-ups that depend on the original change wait until that prerequisite is satisfied.

### Tool skills

A skill that says how to use one tool, such as a BI tool's command line, used together with a job skill. The target repo supplies read-only credentials and the network host in its `.claude/settings.json`. Start with lookups: check which dashboards and semantic-layer definitions use a field before `remove-fields` removes it, and query an added field through the semantic layer. Writes to a tool that is not changed through the repository need a way to publish other than the pull request.

### Skills from past jobs

A job on this repository that writes a new skill. The issue cites past `other` jobs of one kind, and the agent writes the skill and its eval cases from those jobs and from what the owner changed before merging. The owner runs the new evals.

### Update dependencies

Support dependency updates requested through issues. Dependency surveys need the answer outcome.

### Jobs from telemetry

`inspect --issue` proposes an issue, or matches an existing one, for the owner to review and create. Next, publish it without review once the publish check and its evals have earned trust, so that a schedule running `run <owner>/<repo>` works it. Inconclusive assessments identify the missing evidence; a known collection problem that needs action can become its own issue.

The owner queues repair issues for the existing issue-to-PR flow. Inspect again after deployment to verify recovery. Extend collection to sources such as dbt or PostHog as needed, matching their findings against the same issues.

A warehouse query is a source too, such as a site's structured-data findings from Google's URL Inspection API loaded into BigQuery. The assessment separates findings that need no change, such as a job posting that publishes no pay, from ones a change can fix, such as a location parser bug. The pipelines that load and model the data may live in other repositories. The agent reads their tables with read-only credentials that the repository being fixed grants, so each job still changes one repository.

### More job skills

Try each kind of work with the `other` skill first. Write a skill only for the kinds that fail or keep being merged after changes.

- Fix a failing test or pipeline: reproduce the failure, repair the cause and verify the fix.
- Add data tests: turn stated expectations into checks for uniqueness, nulls, relationships or accepted values.
- Rename a field or model: update references, tests and documentation while preserving behavior.
- Add a metric: implement a supplied business definition in the existing models or semantic layer.
- Retire an unused model or source: check for consumers, remove it and clean up references.
- Optimize a slow query: preserve results and demonstrate improvement under comparable conditions.
- Fix a wrong answer from the semantic layer's AI: add the missing synonym or context and show that the question is now answered correctly.

### Verify content and analysis

Check a report, dashboard, query or specified documents against named sources and explicit definitions. Identify conflicting statements, recalculate selected figures and flag unsupported claims. Mark each check as verified, contradicted or unable to verify, with evidence. Start with report numbers; these jobs need the answer outcome.

### Evals

- Baseline: an `eval` option that runs a skill's cases with only the `workshop` skill, to show what the job skill adds.
- Skill file checks in the tests: the name matches the directory, the frontmatter parses and every skill has an eval case.
- Holdout fixture: a second test project that is never used while tuning skills, to show that a skill works beyond `dbt-duckdb`.

### Publishing issues without review

Before `inspect` posts issues itself, block any issue that fails the publish check, and add a second check: a separate model that sees only the proposed issue and the rules for public text, and blocks the issue if it finds a data value. Keep data out of what the inspect agent reads, too, such as row values and failing-row samples in logs, so it has none to repeat.
