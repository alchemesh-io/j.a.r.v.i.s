# all-greens (vendored)

Composite action that passes only when every job in a `needs` context succeeded. It is the single
required status check of this repository: add a job to the `needs` list of the `Required checks` job in
`.github/workflows/ci.yml` and it joins the gate without a settings change.

Vendored unchanged from `doctolib/actions` (`all-greens`, commit `2bedef1bf7ef00c7e3e9bc44e931e80c48a85e4c`),
a fork of [re-actors/alls-green](https://github.com/re-actors/alls-green) by Sviatoslav Sydorenko. The licence
(`LICENSE.md`) travels with the code. The repository cannot call `doctolib/actions` directly: it lives in
another organisation and is internal.

Update by copying the three files again and changing the commit above. Do not edit them in place.

Inputs: `jobs` (required, `${{ toJSON(needs) }}`), `allowed-failures`, `allowed-skips` (comma-separated job names).
