# Architecture builder

A diagram editor whose building blocks are work units, read from GitHub repositories. Users sign in
with GitHub and choose their repositories; each one sees only what their own GitHub account can read.
Diagrams and the repository list stay in the browser. The service writes nothing to disk.

## Signing in

Users sign in with a **personal access token**, which needs no setup, or with **GitHub** through a
GitHub App that you register once (below); the button appears when its client ID and secret are set.

A fine-grained token with **Contents: Read-only** on the repositories to show is enough; for public
repositories only, a token with no permission works. A classic token with the `repo` scope grants
**write** access to all its owner's repositories: prefer fine-grained.

## Register the GitHub App (optional)

Create a **GitHub App** (Settings → Developer settings → GitHub Apps):

- Callback URL: `<public URL>/auth/callback`
- Repository permission **Contents: Read-only**, nothing else. No webhook.
- Install it on the accounts that own the repositories to read.

Then generate a client secret. A classic OAuth App also works, but it needs
`BUILDER_GITHUB_SCOPE=repo` for private repositories, which grants **write** access to all of them:
prefer the GitHub App.

## Run

```bash
export BUILDER_PUBLIC_URL=http://localhost:8080
export BUILDER_GITHUB_CLIENT_ID=... BUILDER_GITHUB_CLIENT_SECRET=...
docker build -f services/architecture-builder/Dockerfile -t architecture-builder .
docker run --rm -p 127.0.0.1:8080:8080 -e BUILDER_PUBLIC_URL \
  -e BUILDER_GITHUB_CLIENT_ID -e BUILDER_GITHUB_CLIENT_SECRET architecture-builder
```

Without Docker (Python 3.12+, no dependency):
`cd services/architecture-builder && python3 -m architecture_builder`.

| Variable | Meaning |
|---|---|
| `BUILDER_PUBLIC_URL` | The URL users open, at the root of its host (default `http://localhost:8080`); https except on localhost |
| `BUILDER_GITHUB_CLIENT_ID` | Of the GitHub App |
| `BUILDER_GITHUB_CLIENT_SECRET` or `..._FILE` | The secret, or a mounted file holding it |
| `BUILDER_GITHUB_SCOPE` | Only for an OAuth App |
| `BUILDER_GITHUB_URL`, `BUILDER_GITHUB_API_URL` | For GitHub Enterprise |

## Repositories

The **Repositories** dialog lists the repositories the GitHub App is installed on and the user can
read, with a search (a public repository can also be typed as `owner/name`), then their branches and
the folders holding markdown, `work-units` ones first. Up to 10 repositories. The list is kept in that
browser's local storage, per account; the server receives it to load the units and does not store it.
Units are read when the page loads. A repository that fails is shown with its error; the others load.

## Diagrams

Builder files (`*.archdiagram.json`) and the builder's `.excalidraw` exports found anywhere in the
chosen repositories are listed under **Diagrams**, searchable by name, block label, work unit, path
or repository. Opening one puts a copy in a new tab; nothing is written back. Per file 1 MB; in all
200 diagrams and 4 MB.

A block (work unit, raw or custom) can show another diagram inside it: select the block and choose
one under **Diagram inside the block**. It is a reference, not a copy: it is read each time it is
drawn, so changes to that diagram show in every block that refers to it. The eye on the block shows
the whole diagram or the block alone. A diagram of the browser (open tab or saved) is referred to by
its name, so renaming it breaks the link, and it exists only in that browser; a repository diagram is
referred to by repository and path, so others who can read it see it too. Exports include what is
shown.

## Work units

A work unit is a markdown file, at any depth under `path`, with a `kind` in its front matter (and,
if it has a `type`, one meaning "work unit"). `index.md`, `log.md` and `README.md` are ignored.

- Name: `metadata.name`, else the file name. Two units with the same kind and name: the repository
  declared first wins.
- References: any `{ kind, name }` value, or a value equal to the `id` of another unit of the same
  repository (`parent: WU-001`).
- `logo`: an image of the same repository (absolute from its root, or relative to the unit), up to
  512 KB. External URLs are ignored, so that viewing never calls a third party.

## Endpoints

`/` editor · `/auth/login`, `/auth/callback`, `POST /auth/token`, `/auth/logout` · `/api/me` · `POST /api/catalog` ·
`/api/repos`, `/api/branches`, `/api/folders` (the picker) ·
`/diagrams/...` · `/healthz`.

## Security

- Anyone with a GitHub account can sign in where the GitHub App allows it; they only get what GitHub
  lets that account read. Access is checked on every load, including when a download is reused.
- The token stays in the server's memory: never sent to the browser, written to disk or logged. The
  browser holds a random session cookie (`HttpOnly`, `SameSite=Lax`, `Secure` on https).
- A session lasts up to 8 hours, and ends when GitHub refuses the token. A restart signs everyone out.
- **Run a single replica**, or use sticky sessions: sessions are not shared.
- One account has at most 3 sessions and one load at a time. Per repository: 3,000 markdown files,
  32 KB of front matter per file and 2 MB in all. A catalog keeps at most 500 logos and 4 MB.
- There is no rate limit. Put one in front of a service exposed to the internet.
