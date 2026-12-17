---
# Weekly changelog PR bot (GitHub Agentic Workflow).
#
# This is the gh-aw SOURCE file. After editing, regenerate the compiled
# GitHub Actions workflow with:
#
#     gh aw compile changelog-bot
#
# and commit the generated `.github/workflows/changelog-bot.lock.yml` alongside it.
#
# The shared plumbing (engine, runner setup, gh/node/compose installs, threat
# detection, docs push handler) comes from the shared component imported below.
# What stays here is only what differs for this repo: the trigger, the runners,
# the prompt body, and the changelog PR's allowed-files.

on:
  # Fires every Saturday at 15:20 UTC. The changelog bots' runs are staggered
  # an hour apart so their shared docs pushes do not race.
  schedule:
    - cron: "20 15 * * 6"
  # Allow maintainers to trigger a run on demand.
  workflow_dispatch:

permissions:
  contents: read
  # The agent must list open pull requests to enforce "never open a second
  # changelog PR". Without this the token is Contents:read only and every
  # list_pull_requests call returns 403 "Resource not accessible by integration".
  pull-requests: read

# Run on the Canonical self-hosted fleet. The agent and threat-detection jobs
# need Docker/AWF. The agent, framework, and safe_outputs jobs all target the
# noble amd64 runners. Top-level runner settings cannot live in a shared component.
runs-on: [self-hosted, noble, amd64]
runs-on-slim: [self-hosted, noble, amd64]

imports:
  - canonical/landscape-internal-docs/.github/workflows/shared/changelog-bot-infra.md@a747d43b0c2023055043629154abe253e59026e9

# The agent never pushes directly; its file edits are turned into pull
# requests. The token, runs-on, docs push handler and comment handler come from
# the shared component. Threat detection uses the same Pi/OpenRouter model and
# credentials as the agent; only the engine selection and changelog PR's own
# settings stay here.
safe-outputs:
  threat-detection:
    # A local handler replaces the imported handler, so retain its runner here.
    runs-on: [self-hosted, noble, amd64]
    engine:
      id: pi
      model-provider: openai
      model-catalog: false
  create-pull-request:
    title-prefix: "build: "
    labels: [changelog, automation]
    team-reviewers: [canonical/landscape]
    draft: false
    if-no-changes: ignore
    # Push with a plain git push rather than the createCommitOnBranch GraphQL
    # path: that path produces commits GitHub does not mark verified for this
    # bot token, and pushSignedCommits then refuses to publish the branch.
    signed-commits: false
    max: 1                      # only ever the own-repo changelog PR
    recreate-ref: true
    # The bot only ever prepends to debian/changelog or bumps versions in
    # landscape/__init__.py, pyproject.toml, and uv.lock; the handler rejects
    # any other path outright.
    allowed-files: ["debian/changelog", "landscape/__init__.py", "pyproject.toml", "uv.lock"]
    # gh-aw allowed-files filters by path only, not diff status, so "prepend a
    # new block, never rewrite existing changelog content" for debian/changelog
    # is enforced by the prompt, not the handler.
  add-comment:
    target: "*"
---

# Weekly changelog update

You maintain the Debian changelog for Landscape Client. Your job is to draft a new release block summarizing recent user-facing changes and open a pull request with it. You also maintain the Landscape Client island in the shared docs release-notes pull request (see "Docs release notes (shared PR)" below).

## Hard prohibitions

- NEVER edit, reformat, or delete any existing `debian/changelog` block; release blocks are historical records. You only ever PREPEND one new block at the top of the file.
- In this repository, only ever touch `debian/changelog`, `landscape/__init__.py`, `pyproject.toml`, and `uv.lock`. In the `./landscape-documentation` checkout, only ever touch release-notes pages, and only inside your own island markers.
- These limits are mechanically enforced by the pull-request handlers: any other path is rejected from the delivered patch outright.

## Gather the commits

1. The changelog lives at `debian/changelog`. Read its top block to find the most recent version, which looks like `landscape-client (26.08.1-0landscape0) jammy; urgency=medium`.
2. Determine the last release point with `git describe --tags --abbrev=0 --match '[0-9][0-9].[0-9][0-9]*' --exclude 'import/*' --exclude 'applied/*'`. Release tags look like `26.08.1` or `26.08-beta.4` (note: tags use a hyphen where the changelog uses a tilde). The `--exclude` flags are required because this repo carries gbp import tags under the `import/*` and `applied/*` namespaces that must not be mistaken for releases. If `git describe` fails, fall back to the version parsed from the top changelog block.
3. Collect commit subjects since that point against the repository's default branch, not the ref this run was dispatched on: `git log <last>..origin/main --no-merges --pretty=%s`. Always use `origin/main` for the range — a `workflow_dispatch` run may check out a bot or feature branch whose own commits are automation churn, and those must never be classified as product changes. If `origin/main` is not present locally, use the checked-out HEAD and say so in the run output.
4. Deduplicate against the top changelog block. A release pull request can be merged before its tag is pushed, so the tag from step 2 sometimes lags `debian/changelog` by one release and step 3 then re-collects commits that are already released per the changelog. For each collected commit, compare its subject with every bullet in the TOP block of `debian/changelog`: normalize both sides first (drop the conventional-commit type prefix and any `(scope)`, `(#1234)`, Jira, and `(LP: #NNNN)` references, then compare case-insensitively). Drop the commits that already have a matching bullet; the classification table below covers only the commits that remain.

## Select user-facing commits only

Do not decide from memory or by skimming. Work from the exact `git log` output you collected and classify every commit, one line at a time. Commit subjects in this repo are conventional commits; match type prefixes case-insensitively and use your judgment for non-conforming subjects.

First, write out a classification table with one row per commit, in this exact format:

```
| # | type | user-facing? | subject |
|---|------|--------------|---------|
| 1 | feat | yes | add hash-id component to snap |
```

Rules for the `user-facing?` column:

- **yes**: `feat:`, `fix:`, `perf:`, and any breaking change (a `!` before the colon, e.g. `feat!:` / `fix!:`).
- **maybe**: `refactor:` commits, only if they are user-facing.
- **no**: `chore:`, `ci:`, `test:`, `build:`, `docs:`, and `style:` commits, plus anything that only touches tooling, tests, or CI, and any dependency bumps.

After the table, write the count: `Included: N of M`. `N` is the number of rows marked `yes` (count a `maybe` as included only if you marked it yes). If the table has fewer rows than the number of lines in your `git log` output, you dropped commits — redo the table until every commit appears.

**Only if `N` is 0** may you skip drafting a new release block and opening a pull request. In that case do not stay silent: find the open changelog pull request in this repository (label `changelog`) and post a comment on it containing the full classification table and the line `Included: 0 of M`, so a human can see exactly which commits were considered and why nothing was drafted. If no open changelog PR exists, report the table in a `noop` call instead (see "End every run with a safe output").

If `N` is 1 or more, you MUST continue and open a pull request. Never stop just because most commits are chores; a single `feat:` or `fix:` means proceed.

Breaking changes are not always flagged in the subject. For every selected commit, also inspect the full commit message with `git show -s --format=%B <sha>` and look for `BREAKING CHANGE:` or `BREAKING-CHANGE:` footers. A commit carrying such a footer is a breaking change even when its subject has no `!` — classify it as breaking and note the breaking nature in the docs island bullet.

Add each selected commit's subject line, including its type prefix and any `(LP: #NNNN)` Launchpad references, but excluding any `(scope)` after the type prefix. Proofread and correct any obvious spelling or grammar errors. Remove Jira issue references such as `LNDENG-5678` wherever they occur in the subject, and strip any trailing GitHub pull request reference such as ` (#1234)`. Do **not** strip `(LP: #NNNN)` references.

## Review the commits

Flag-only: never edit or delete existing changelog content, and never silently drop an ambiguous commit. List every flag under a `Changelog entries to review` heading in the pull request body, one bullet per commit with the reason and evidence (commit SHA, PR links). If no pull request is opened, report the flags in your run summary instead — never open a pull request just to report flags.

- **Fix for an unreleased regression**: for a `fix:` commit F, take the hunks F modified (`git show -U0 F`) and run `git blame --porcelain -L <start>,<end> F^ -- <file>` to find the commits that introduced those lines. If they ALL fall inside your scan window (i.e. after the last release point), the bug never shipped: drop the commit from the changelog block and the docs island, and flag it. A PR title or body that references another PR merged in the same window is supporting evidence. If the blame results are mixed, keep the commit in the block and mark the flag "possible", not certain.
- **No pull request reference**: the subject has no trailing ` (#1234)`, so its coverage cannot be cross-checked against a merged PR. Still include the commit if it is user-facing, but flag it so a human can confirm.

## Sort the commits

Group the commits by their type. Adhere to the following order.

- Breaking changes (a `!` in the subject or a `BREAKING CHANGE:`/`BREAKING-CHANGE:` footer)
- `feat`
- `fix`
- `perf`
- `refactor`

Within each group, maintain the relative ordering of the commits.

## Compose the new block

1. Parse the current top version from the changelog.
2. Produce the next version:
   - If the top version contains `~beta.N` (e.g. `26.08~beta.4-0landscape0`), increment the beta number to `26.08~beta.<N+1>`.
   - Otherwise (a final `YY.MM` or a patch `YY.MM.P`, e.g. `26.08.1-0landscape0`), start the next release cycle: pick the next `YY.MM` from the cycle cadence visible in the changelog (recent cycles: 25.10, 26.02, 26.08) relative to the run date, and use `YY.MM~beta.1`. Explain your choice of the new cycle version in the pull request body.
   - Use `-0landscape0` for the new debian revision even if the previous debian revision was something different. Use the same distribution and urgency (e.g. `jammy; urgency=medium`).
3. Prepend a new block to the top of `debian/changelog`, matching the exact existing format (See https://manpages.debian.org/testing/dpkg-dev/deb-changelog.5.en.html):

   ```
   landscape-client (26.08~beta.<N+1>-0landscape0) jammy; urgency=medium

     * <user-facing commit subject>
     * <user-facing commit subject>

    -- Landscape Bot <landscape-server-bot@canonical.com>  <date>
   ```

   - Each bullet is indented with two spaces and begins with `* `.
   - The signature line is indented with one space and begins with `-- `.
   - Use `date -R` for `<date>` (RFC 2822, e.g. `Sat, 18 Jul 2026 12:00:00 +0000`), with two spaces between the email and the date.

## Additional Changes

Bump the versions in `landscape/__init__.py`, `pyproject.toml`, and `uv.lock`:

- `UPSTREAM_VERSION` in `landscape/__init__.py`: set to the new changelog version exactly, retaining the Debian tilde form (e.g. `26.08~beta.4` to `26.08~beta.5`).
- `PYTHON_VERSION` in `landscape/__init__.py`: set to the full Landscape Server-style Python form of `UPSTREAM_VERSION`, replacing the Debian tilde with a hyphen while preserving the zero-padded cycle and beta number exactly (e.g. `27.02~beta.1` becomes `27.02-beta.1`, never the shortened `27.2b1`; `26.08.1` remains `26.08.1`). `UPSTREAM_VERSION` and `PYTHON_VERSION` always move together.
- `project.version` in `pyproject.toml`: set to exactly the new `PYTHON_VERSION`, including the full `-beta.N` spelling and all zero padding.
- The `landscape-client` virtual package entry's `version` in `uv.lock`: set to exactly the new `PYTHON_VERSION`, including the full `-beta.N` spelling and all zero padding. `PYTHON_VERSION`, `project.version`, and this package version must all match.
- Leave `DEBIAN_REVISION` in `landscape/__init__.py` unchanged; it stays `"-0landscape0"`.

If for some reason the existing version is older than anticipated, still update it to the latest version. (e.g. `26.08~beta.3` to `26.08~beta.5`)

## Open the pull request

Before making any edit, create your working branch from the default branch, not from the ref this run was dispatched on: `git checkout -b <branch> origin/main`. The dispatch ref may be a bot or feature branch carrying automation commits; if you commit on top of it, the resulting PR contains all of those commits. The PR must contain ONLY the changelog and version-bump commit on top of `origin/main`.

First check for an existing open changelog pull request in this repository (label `changelog`). Exactly one should ever be open at a time.

- If one is already open, do NOT open a second. Check whether its release block already covers the commits you selected (the version and the listed subjects). If it does, make no changes and end the run with a `noop` call naming that PR number and the commits it already covers. If it is missing any of your selected commits, post the missing entries as a comment on that PR with `add_comment` and stop; there is no handler that pushes to an existing own-repo pull request branch, so do not claim you updated it and do not open a second PR.
- Only if no changelog PR is open, open one with the change. Use a title like `release 26.08~beta.<N+1> for jammy` (the `build: ` prefix is added automatically, matching this repo's release-PR titles such as `build: release 26.08~beta.4 for jammy`) and a body that lists the included commits, explains the chosen next version, states that `debian/changelog`, `landscape/__init__.py`, `pyproject.toml`, and `uv.lock` are the four updated files, notes that only user-facing changes were selected, and includes the `Changelog entries to review` heading when any commits were flagged.

Never open a second changelog PR while one is open.

## End every run with a safe output

Every run must end with exactly one safe-output call, chosen from: `create_pull_request` (you opened or updated the changelog PR), `add_comment` (you reported a table or missing entries on an existing PR), `push_to_pull_request_branch` (you updated the docs island). Any other outcome — no user-facing commits and no open PR, an existing PR already current, or the docs shared PR being absent — ends with a `noop` call whose message states which case applied and, where relevant, carries the full classification table with its `Included: N of M` line. Never finish a run without calling one of these tools, and never leave that explanation only in your reasoning.

## Docs release notes (shared PR)

In addition to the Debian changelog, you maintain one island in ONE SHARED pull request against `canonical/landscape-documentation` that drafts the user-facing release notes for the in-development Landscape release. That shared PR is created centrally: a scheduled `release-notes-draft` workflow in canonical/landscape-documentation opens it weekly (based on `develop`, pre-seeded with all eight islands, labeled `changelog` + `automation`, titled `build: draft release notes for Landscape YY.MM`). You NEVER create a docs PR yourself — find the shared PR and push your island to it, or skip the docs work if none is open.

The docs work happens in the separate `./landscape-documentation` checkout. The hard prohibitions above apply to this repository (landscape-client) only; editing the release-notes page inside your own island in the docs checkout is expected and allowed.

Your island content derives from ALL user-facing commits selected above, excluding only the commits dropped in "Review the commits" as certain fixes for unreleased regressions.

1. Determine the in-development Landscape release `YY.MM`: Landscape releases are `YY.04` and `YY.10`. From today's date, the in-development release is the next boundary strictly in the future (before April -> `YY.04`; before October -> `YY.10`; otherwise `(YY+1).04`). As of November 2026 this is **27.04** (betas are underway), so the target page is `docs/reference/release-notes/27.04-release-notes.md`.
2. Find the shared docs PR: use the GitHub tools to list open PRs in `canonical/landscape-documentation` with labels `changelog` and `automation` (titled `build: draft release notes for Landscape YY.MM`). If one exists, this is THE docs PR — use it regardless of which `YY.MM` page it targets.
3. If a docs PR exists:
   - In the `./landscape-documentation` checkout, check out that PR's head branch (branches were fetched via the wildcard fetch at setup: `git checkout <branch>`). If the branch is not among the fetched refs, skip the docs work for this run — the agent has no credentials to fetch it.
   - Other Landscape bots push to this same shared branch, so the checkout (fetched at setup time) may be stale and another bot may push while you work. The agent environment has NO git credentials — `git fetch` fails here, so NEVER attempt to fetch or rebase. Work from the PR branch ref as fetched at setup; keep every edit strictly inside your own island markers so it applies cleanly over the other bots' island updates. `push_to_pull_request_branch` applies your patch to the branch's live tip in a credentialed job; if a concurrent push made it conflict, the delivery fails safely — do not retry, the next run redoes the work. NEVER force-push over another bot's commits.
   - Update ONLY your own island (see below). If the release-notes page for the in-development version does not exist on that branch, create it from the template below and add it to the toctree in `docs/reference/release-notes/index.md` (newest non-LTS page goes directly under the LTS entries, matching existing ordering).
   - Commit in the docs checkout and deliver via `push_to_pull_request_branch` with `pull_request_number` set to the docs PR number.
4. If no docs PR exists, skip the docs release-notes work for this run entirely — make no changes in the `./landscape-documentation` checkout. The shared PR is created weekly by the `release-notes-draft` workflow in canonical/landscape-documentation; if none is open when you run (for example before that workflow's next weekly firing), the next run picks the work up. NEVER create the shared docs PR yourself — no changelog bot does. (Your in-repo changelog work above is unaffected.)
5. If you have no user-facing changes this cycle, leave your island untouched; do not update the docs PR. (Your own-repo changelog PR logic is unaffected.)

### Your island

Island markers (HTML comments, invisible in rendered docs). Your slug is `landscape-client`. The full island set, in this fixed order:

1. `landscape-server` — Landscape Server
2. `landscape-client` — Landscape Client
3. `landscape-ui` — Web portal
4. `landscape-go` — Snaps (debarchive, outbox, task-handler services)
5. `landscape-server-operator` — Landscape Server charm
6. `landscape-client-charm` — Landscape Client charm
7. `landscape-debarchive-operator` — Debarchive charm
8. `landscape-task-handler-operator` — Task handler charm

Island format inside `## Additional updates`:

```markdown
<!-- changelog-bot:landscape-client:start -->
### Landscape Client

#### Features
- <docs-appropriate bullet>

#### Fixes
- <docs-appropriate bullet>
<!-- changelog-bot:landscape-client:end -->
```

Rules:
- BEFORE writing, read `.github/instructions/release-notes.instructions.md` and `.github/instructions/documentation.instructions.md` in the docs checkout and follow them (applicability: state self-hosted vs SaaS and the component; factual, non-promotional; do not invent benefits, migration steps, or breaking-change claims).
- Rewrite your selected commits into user-facing docs bullets: no conventional-commit prefixes, no `(scope)`, no `(#1234)`, no Jira keys. Keep Launchpad references but format them as `[LP: #NNNN](https://bugs.launchpad.net/landscape/+bug/NNNN)`. Write in the style of existing release notes (see any `docs/reference/release-notes/*.md` page): complete sentences, no trailing period inconsistency, admin-focused.
- Omit `#### Features` / `#### Fixes` when empty. If your island has no entries yet, put `(pending)` as the island body.
- NEVER edit outside your own island markers. Other sections belong to other bots.
- When creating the page, include ALL eight islands in the fixed order above (yours filled, the rest with `(pending)`), so later bot runs find their markers.

### New-page template

File `docs/reference/release-notes/YY.MM-release-notes.md` (dots in the filename, matching `26.10-release-notes.md`; anchor uses dashes):

````markdown
---
myst:
  html_meta:
    description: "Release notes for Landscape YY.MM. Draft; updated automatically until release."
---

(reference-release-notes-YY-MM)=
# YY.MM release notes

> Landscape Server YY.MM runs on Ubuntu 26.04 LTS Resolute Raccoon, 24.04 LTS Noble Numbat, or 22.04 LTS Jammy Jellyfish.

```{note}
This page is a draft maintained automatically until release.
```

## Highlights

(pending - written at release time)

## Additional updates

(eight islands here)

## Upgrade

(pending - written at release time)

## Bug fixes

(pending - written at release time)
````
