# yt-dlp-cookie-master

A [yt-dlp](https://github.com/yt-dlp/yt-dlp) plugin that transparently injects
encrypted cookies from [Cookie Master](https://codeberg.org/snowfox-rubait-96/cookie-master)
into your downloads — no process substitution, no plaintext cookie files, no wrappers.

## How it works

1. You send cookies from your browser using the Cookie Master extension (encrypted with your public key before they leave the browser)
2. This plugin calls `cookie-jar use <profile>` before each download, decrypts cookies into memory only, and feeds them directly to yt-dlp
3. You run `yt-dlp` exactly as you always have

Cookies are **never written to disk** during this process — they live in a RAM-backed buffer for the duration of the download.

## Install

```bash
pip install yt-dlp-cookie-master
```

The plugin will automatically download the correct `cookie-jar` binary for your
platform (Linux, macOS, Windows) on first use. No Rust or Cargo required.

If you prefer to install `cookie-jar` manually, build it from source:
```bash
git clone https://codeberg.org/snowfox-rubait-96/cookie-master
cd cookie-master/cookie-jar && cargo build --release
sudo cp target/release/cookie-jar /usr/local/bin/
```

## First use

Run any yt-dlp command as normal:

```bash
yt-dlp "https://youtube.com/watch?v=..."
```

On first run, the plugin will:
1. Ask which cookie profile to use (shows your saved profiles)
2. Ask for your master password (silent input)
3. Optionally save the profile choice so you don't have to pick again

After that, every download only needs:
```
[CookieMaster] 🔑  Master password:
[CookieMaster] ✅  Cookies loaded (profile 1).
```

## Skip the prompt

If you're running in a script, set the password via env var:

```bash
read -rs COOKIE_JAR_PASSWORD && export COOKIE_JAR_PASSWORD
yt-dlp "https://youtube.com/watch?v=..."
```

## Use a specific profile for one download

```bash
yt-dlp --use-postprocessor "CookieMaster:profile=2" "https://..."
```

## Reset saved config

```bash
rm ~/.config/yt-dlp/cookie-master.json
```

## Security

- Cookies are encrypted in-browser before transmission (age/X25519)
- The `cookie-jar` listener verifies requests with Bearer token + HMAC-SHA256 signing
- Decryption happens in memory only — cookies are never written to disk
- The master password is passed to `cookie-jar` via environment variable, not command-line arguments (so it never appears in `ps aux`)

## Requirements

- Python 3.8+
- yt-dlp
- Cookie Master browser extension + `cookie-jar init` already run

## License

MIT
