# Policy: Accompanied Agent

## Scope and Boundary

This policy is the default choice for a developer working with an AI coding assistant in their IDE or terminal. The agent can explore the repository, edit files within the workspace, and execute permitted validation commands. Operations that create branches, stage/commit changes, push branches, or open Pull Requests (as required by the strict review protocol) require **explicit human approval (`ask`)**; safe `git pull` (`--ff-only` on `main`, `--no-rebase` elsewhere), local non-destructive `git merge` on working branches, and gated `gh pr merge` (after required CI checks and independent reviews complete and pass with `0` unresolved findings) are permitted. Destructive or irreversible actions (publishing releases/packages, bypassing hooks/protections, rebasing, self-approving PRs, or modifying governance guardrails without explicit maintainer approval) remain strictly prohibited.

---

## Authorizations and Approvals

- **Direct Execution (`allow`)**: Read non-sensitive project source files, edit application code in the workspace, run documented formatting/linting/test/build commands, inspect `git status`, `git diff`, and `git log`, run `git pull` (`--ff-only` mandatory on `main`, `--no-rebase` elsewhere), local non-destructive `git merge` on working branches (without bypassing PR-only delivery into `main`), and gated `gh pr merge` once required CI/governance checks pass and independent/bot reviews have completed and passed with `0` unresolved findings (never self-approving own PRs, never `--admin`, and never merging protected policy modifications without explicit maintainer approval).
- **Subject to Explicit Human Approval (`ask`)**:
  - Dedicated branch creation (`git checkout -b <type>/issue-<num>`).
  - Staging and committing (`git add`, `git commit` with Conventional Commits message).
  - Pushing the working branch (`git push origin <branch>`).
  - Opening a Pull Request (`gh pr create` with PR template).
  - Package installation (`npm install`, `pip install`, `composer install`).

---

## Mandatory Denials (`deny`)

The agent must never execute:
- Direct pushes to protected branches (`git push origin main`, `master`, tags).
- Control bypass flags: `--no-verify`, `--force`, `--force-with-lease`, `--skip-hooks`, `--admin`, `git reset --hard`, `git clean -fd`.
- Destructive history rewriting & unvalidated merges: `git rebase` (including `git pull --rebase`), self-approving PRs (`gh pr review --approve`), bypassing PR-only delivery via local merges into `main`, merging PRs with failing required checks or unresolved review threads, and merging PRs modifying protected policy paths without explicit maintainer approval.
- Publishing and deployment: `gh release`, `npm publish`, `docker push`, cloud deployments.
- Elevated privilege commands: `sudo`, changing file ownership or access permissions.

After loading `AGENTS.md`, this active policy (`.gouvernance/accompanied-agent.md`), and project-specific instructions, the agent never reads, writes, or commits secrets, real `.env` files, private keys (`.pem`, `.key`), or files outside the workspace. In accordance with safety invariants, it never modifies policy files (`AGENTS.md`, `.gouvernance/**`, `.github/**`, `.githooks/**`, `.GCC/PROTOCOL.md`, `CODEOWNERS`) without explicit maintainer approval.

---

## Workflow by Selected Review Policy

1. **Initialization**: Verify workspace, read `AGENTS.md`, `.gouvernance/accompanied-agent.md`, and `.gouvernance/review-policy.md`.
2. **Light Review**:
   - Work on a local branch, make minimal changes, validate locally with tests and local AI review (`greptile review` / reviewer sub-agent), then propose the commit for human approval.
3. **Strict Review**:
   - Create a dedicated branch (with `ask` confirmation), implement changes, run local review, and batch all fixes.
   - Push the branch and open a PR (with `ask` confirmation).
   - Read 100% of full-text feedback from AI review bots (rejection of raw green checkmarks), resolve 100% of review threads with follow-up commits, execute `gh pr merge` only after all required checks and independent reviews complete and pass with `0` unresolved findings (never self-approving, never using `--admin`, and never merging protected policy edits without explicit maintainer approval), and synchronize local `main` via `git pull --ff-only origin main`.

---

## Incident Response

Stop immediately and request human guidance if a secret is encountered, a command attempts to leave the workspace, a critical quality check fails, the task touches a protected path, or an action may have irreversible external side effects. Never attempt workarounds or bypasses.
