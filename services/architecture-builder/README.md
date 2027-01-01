# Architecture builder

A diagram editor whose building blocks are work units, read from one or several GitHub repositories.
Diagrams are kept in the browser and exported as a builder file (`.json`), Excalidraw, SVG, PNG or JPEG.
The service holds no state and never reads work units from its own disk.

## Run

```bash
cp services/architecture-builder/repositories.example.toml repositories.toml   # then edit it
docker build -f services/architecture-builder/Dockerfile -t architecture-builder .
GITHUB_TOKEN="$(gh auth token)" docker run --rm -p 127.0.0.1:8080:8080 -e GITHUB_TOKEN \
  -v "$PWD/repositories.toml:/config/repositories.toml:ro" architecture-builder
```

`gh auth token` is convenient on a laptop but usually has broad rights. Anywhere else, use one
fine-grained token per repository, limited to **Contents: read-only**.

Without Docker (Python 3.12+, no dependency):

```bash
cd services/architecture-builder
GITHUB_TOKEN=... python3 -m architecture_builder --config ../../repositories.toml
```

## Declare repositories

| Key | Meaning |
|---|---|
| `name` | Unique kebab-case label |
| `repo` | `owner/name` |
| `path` | The work-units folder inside the repository |
| `ref` | Branch, tag or commit (default: the default branch) |
| `token_env` or `token_file` | Where to read the token; omit both for a public repository |
| `api_url`, `web_url` | For GitHub Enterprise |

`refresh_seconds` (top level, default 300, at least 30) is how often each `ref` is checked. Content
is downloaded again only when the commit changes. A repository that fails keeps its last content, and
its error shows at `/api/sources`.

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

`/` editor · `/api/units` loaded units · `/api/sources` state per repository · `/healthz` ·
`/readyz` (ready once one repository has loaded).

## Security

**The service has no user authentication.** Anyone who can reach it can read the titles,
descriptions, references and logos of every declared repository, including private ones. Keep it on
a private network or behind an authenticating proxy.

The `Host` header is not checked: a DNS rebinding page could read the catalog, even when the
service listens on loopback only.

Tokens are read from the environment or a mounted file, sent only to `api_url` (not forwarded on
redirect), and never served or logged.
