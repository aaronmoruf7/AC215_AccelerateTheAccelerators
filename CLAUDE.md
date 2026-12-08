# Rules for this repo

Read this before changing anything. Applies to people and to AI assistants.

## Git

**From Milestone 5 onwards, `main` is the branch.** It is the default branch, it is what gets
graded, and it is what deploys. Everything from `milestone4` is already merged into it, so there
is nothing left on the old branch to go back for.

**Nobody commits to `main` directly.** Work on your own branch and open a pull request:

```bash
git checkout main
git pull
git checkout -b yourname/what-youre-doing
# ... do the work, commit ...
git push -u origin yourname/what-youre-doing
gh pr create --base main
```

Someone else glances at it and merges. Takes a minute and means the graded branch is never broken.

**Merging to `main` deploys.** The `deploy` job in `ci.yml` builds the front end, applies the
Kubernetes manifests and waits on all three rollouts, so a merge reaches
http://34.23.98.253 within a few minutes. That is the reason the pull request matters more
than it used to: a broken merge is now a broken live site, not just a broken branch.

- `milestone4` and `milestone3` are frozen history. Do not branch from them and do not target
  them — a pull request based on `milestone4` will pass its checks and still never reach the
  graded branch or the deployed app.
- `git pull` on `main` before starting a new branch.
- Small commits with a real message. Not "updates".

## Never commit

- **Data.** No `.csv`, `.xlsx`, `.parquet`, no files over 10MB. Our dataset is licensed and the repo
  is graded — data lives in the bucket, tracked by DVC.
- **Secrets.** No service account keys, no `.env`, no tokens, no passwords. `.env.example` shows the
  shape; the real `.env` stays local.
- If you think something is an exception, ask the team first.

**`.gitignore` will ignore your file without telling you.** `*.json` and `*.log` are blanket-ignored
— the first because GCP key files have unpredictable names and that rule is what stops one being
committed. If a file you want is missing after `git add`, that is why. Add a `!` exception next to
the others rather than deleting the rule. Check with `git check-ignore -v <file>`.

## Structure

- One component per folder under `src/`. Don't create new top-level folders.
- Each container gets its own `Dockerfile` and `pyproject.toml`, managed with `uv`.
- `docker-compose.yml` is shared by everyone. Tell the team before changing it.

## Cloud

- Project is `ac215-aaron`. Don't create resources in any other project.
- Containers get credentials from the machine they run on, not from a key file. `docker-compose.yml`
  names no credential path, so the Google library asks the machine — on the VM, the metadata server.
  A laptop is the exception: `cp docker-compose.override.yml.example docker-compose.override.yml`
  (untracked) and run `gcloud auth application-default login`. Don't put a credential path back in
  the committed compose file.
- Stop the VM when you are done: `gcloud compute instances stop ac215-dev --zone=us-east1-b`

See `docs/environment-setup.md` for how the environment was built.

## Before you push

- Does it run? `docker compose up` should still work.
- Did you add a file that shouldn't be tracked? `git status` before `git add`.
- Did you document what you built? Each `src/` folder has a README — keep it current.
