# Contributing to yt-dlp-cookie-master

A yt-dlp postprocessor plugin that fetches age-encrypted cookies from
[Cookie Master](https://github.com/snowfox-rubait/cookie-master) via
`cookie-jar use` and injects them into yt-dlp in memory — no plaintext
`cookies.txt` on disk.

> **Never share real cookies, age private keys/identities, auth tokens, passwords, or encrypted bundles** — not in issues, PRs, screenshots, or chat. Anyone with your cookies has your sessions. Use dummy data (`example.com`, throwaway keys) for reports and demos.

## Layout

- `yt_dlp_plugins/postprocessor/cookie_master.py` — the whole plugin
  (config, `cookie-jar` discovery/download, cookie fetching, postprocessor)
- `pyproject.toml` — packaging (setuptools, Python 3.8+, depends on yt-dlp)
- `.github/workflows/ci.yml` — install + import smoke test on push/PR

There is currently no test suite and no release/PyPI workflow; both are
tracked as issues. Contributions there are especially welcome.

## Dev setup

```bash
git clone https://github.com/snowfox-rubait/yt-dlp-cookie-master
cd yt-dlp-cookie-master
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
python -c "from yt_dlp_plugins.postprocessor.cookie_master import CookieMasterPP"
```

End-to-end testing needs a `cookie-jar` binary on `PATH` and a throwaway jar
(`cookie-jar init` in a scratch config) with a dummy profile — never test or
paste logs with real cookies or your real master password.

## Before submitting a PR

- The install + import smoke test above passes (CI runs it).
- State your Python and yt-dlp versions and how you tested.
- Keep the security model: password via environment/interactive prompt only
  (never argv), cookies in memory only (never a temp file), no logging of
  cookie contents or passwords.
- Larger changes: open an issue first.

## Security disclosure

See [SECURITY.md](SECURITY.md). Do not file exploitable details — or any real
credentials — in a public issue.
