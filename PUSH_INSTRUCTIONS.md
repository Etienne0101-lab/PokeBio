# Pushing POKÉBIO to GitHub — instructions

**Status: push is blocked pending the user's GitHub login.** `gh auth status`
reports "You are not logged into any GitHub hosts." No remote has been
created and no remote URL has been invented. The local repo is ready:
`git init` done, initial commit on `main`.

## Step 1 — Log in to GitHub

```bash
gh auth login
```

Choose GitHub.com, HTTPS, and log in with your browser (recommended), or
paste a personal access token when prompted.

## Step 2 — Create the repo and push (recommended)

From `~/workspace/pokebio`:

```bash
gh repo create PokeBio --public --source=. --push
```

This creates the public `PokeBio` repository under your account, adds it as
`origin`, and pushes `main`. Verify at https://github.com/<your-username>/PokeBio.

## Alternative — manual remote

If the repo already exists on GitHub (e.g. you created it in the web UI):

```bash
git remote add origin https://github.com/<your-username>/PokeBio.git
git push -u origin main
```

(Use the SSH URL `git@github.com:<your-username>/PokeBio.git` instead if
you prefer SSH and have a key registered.)

## After pushing

- GitHub Actions (`.github/workflows/ci.yml`) will run pytest + the frontend
  build on every push to `main`.
- Check that CI is green; the workflow installs `backend/requirements.txt`
  (which lists Mesa as optional — the simulation falls back deterministically
  if Mesa is absent).
- To deploy: follow `docs/DEPLOYMENT.md` (`docker compose up --build`).
