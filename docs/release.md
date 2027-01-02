# How a release is made

1. Raise `version` in `custom_components/tars/manifest.json` and on the badge of both README, run `.local/venv-ha/bin/python tools/release/keep.py`, and commit it.
   That keeps the settings of an invented home as this version writes them. Every later version is tested with them, so that no update loses anything. What is new in the settings belongs into `extras` there.
2. `sh dev/check.sh all` on a computer that has the private blocklist. GitHub only knows the public rules.
3. Tag that commit with the same version, `v1.1.0`, and push the tag.
4. GitHub runs all checks, builds the interface, packs `tars.zip` and makes a **draft**. Nobody else sees it.
5. Read the draft, write down what changes for people at home, and publish it. From then on the Marketplace offers it.

The zip has to be in the release before it is published. That is why the draft comes first.

## The checks on GitHub

| File in `.github/workflows` | What it does |
|---|---|
| `checks.yml` | `sh dev/check.sh`, and the invented homes in a real Home Assistant |
| `validate.yml` | what Home Assistant (hassfest) and the Marketplace (HACS) ask of an integration, also once a week |
| `release.yml` | the draft |

Everything they use from others is pinned to one commit, with the version beside it. No check needs a secret.

## Once, when the project becomes public

- **Settings, Advanced Security:** switch on *Private vulnerability reporting*. Without it the link in [SECURITY.md](../SECURITY.md) leads nowhere.
- **About:** a description and a few topics, such as `home-assistant`. The Marketplace asks for both.
- **Actions, Validate:** run it by hand. The part for the Marketplace is skipped while the project is private.
