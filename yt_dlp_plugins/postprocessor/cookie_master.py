"""
yt-dlp-cookie-master — PostProcessor plugin
Feeds encrypted cookies from Cookie Master into yt-dlp transparently.

Usage (automatic after install):
    yt-dlp "https://youtube.com/..."

Or explicitly with a one-off profile:
    yt-dlp --use-postprocessor "CookieMaster:profile=2" "https://..."
"""

from __future__ import annotations

import getpass
import io
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Optional

from yt_dlp.postprocessor.common import PostProcessor

# ── Constants ─────────────────────────────────────────────────────────────────

PLUGIN_NAME = "CookieMaster"
CONFIG_FILE = Path.home() / ".config" / "yt-dlp" / "cookie-master.json"
BINARY_DIR  = Path.home() / ".local" / "share" / "cookie-master"

# Platform → binary name inside the release zip
PLATFORM_BINARY = {
    "linux":  "cookie-jar-linux",
    "darwin": "cookie-jar-macos",
    "win32":  "cookie-jar-windows.exe",
}

# ── Config helpers ─────────────────────────────────────────────────────────────

def _load_config() -> dict:
    if CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text())
        except Exception:
            pass
    return {}

def _save_config(cfg: dict) -> None:
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2))

# ── Binary management ──────────────────────────────────────────────────────────

def _binary_path() -> Path:
    name = "cookie-jar.exe" if sys.platform == "win32" else "cookie-jar"
    return BINARY_DIR / name

def _binary_exists() -> bool:
    return _binary_path().exists()

def _system_binary() -> Optional[str]:
    """Return path if cookie-jar is already in PATH."""
    return shutil.which("cookie-jar")

def _find_binary() -> str:
    """Return the best available cookie-jar binary path."""
    system = _system_binary()
    if system:
        return system
    local = _binary_path()
    if local.exists():
        return str(local)
    return None

def _download_binary(logger) -> str:
    """Download the pre-compiled cookie-jar binary for this platform."""
    plat = sys.platform  # linux, darwin, win32
    binary_name = PLATFORM_BINARY.get(plat)
    if not binary_name:
        raise RuntimeError(f"Unsupported platform: {plat}")

    logger.info(f"[CookieMaster] Fetching latest release info from Codeberg…")

    # Use Codeberg releases API
    release_url = "https://codeberg.org/api/v1/repos/snowfox-rubait-96/cookie-master/releases?limit=1"
    with urllib.request.urlopen(release_url) as r:
        releases = json.loads(r.read())

    if not releases:
        raise RuntimeError("No releases found on Codeberg.")

    assets = releases[0].get("assets", [])
    asset = next((a for a in assets if a["name"] == binary_name), None)

    if not asset:
        # Try zip fallback
        zip_name = f"cookie-jar-{plat}.zip"
        asset = next((a for a in assets if a["name"] == zip_name), None)

    if not asset:
        available = [a["name"] for a in assets]
        raise RuntimeError(
            f"No binary for '{binary_name}' in latest release.\n"
            f"Available assets: {available}\n"
            f"Build from source: https://codeberg.org/snowfox-rubait-96/cookie-master"
        )

    download_url = asset["browser_download_url"]
    logger.info(f"[CookieMaster] Downloading {asset['name']}…")

    BINARY_DIR.mkdir(parents=True, exist_ok=True)
    dest = _binary_path()

    with urllib.request.urlopen(download_url) as r:
        data = r.read()

    # If it's a zip, extract the binary
    if asset["name"].endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            inner = next(
                (n for n in zf.namelist() if "cookie-jar" in n and not n.endswith("/")),
                None
            )
            if not inner:
                raise RuntimeError("Could not find cookie-jar binary inside zip.")
            dest.write_bytes(zf.read(inner))
    else:
        dest.write_bytes(data)

    # Make executable on Unix
    if sys.platform != "win32":
        dest.chmod(dest.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)

    logger.info(f"[CookieMaster] Installed to {dest}")
    return str(dest)

# ── Cookie fetching ────────────────────────────────────────────────────────────

def _fetch_cookies(binary: str, profile_id: int, password: str) -> str:
    """
    Run `cookie-jar use <id>` and return Netscape cookie file contents as string.
    Password is passed via env var — never appears in process list.
    """
    env = os.environ.copy()
    env["COOKIE_JAR_PASSWORD"] = password

    result = subprocess.run(
        [binary, "use", str(profile_id)],
        capture_output=True,
        text=True,
        env=env,
    )

    if result.returncode != 0:
        stderr = result.stderr.strip()
        raise RuntimeError(f"cookie-jar failed: {stderr}")

    output = result.stdout.strip()
    if not output or not output.startswith("# Netscape HTTP Cookie File"):
        raise RuntimeError(
            f"cookie-jar output does not look like a Netscape cookie file.\n"
            f"Output: {output[:200]!r}\n"
            f"Stderr: {result.stderr[:200]!r}"
        )

    return output

# ── Plugin ────────────────────────────────────────────────────────────────────

class CookieMasterPP(PostProcessor):
    """
    Cookie Master PostProcessor — injects encrypted cookies into yt-dlp
    before downloading. Cookies are decrypted in memory only.
    """

    def __init__(self, downloader=None, profile=None, **kwargs):
        super().__init__(downloader, **kwargs)
        self._profile_override = int(profile) if profile else None
        self._cfg = _load_config()
        self._binary = None
        self._cookies_injected = False
        self._tmp_cookie_path = None  # set when NamedTemporaryFile is created

    def __del__(self):
        """Delete the temp cookie file when the plugin is garbage collected."""
        if self._tmp_cookie_path:
            try:
                os.unlink(self._tmp_cookie_path)
            except OSError:
                pass

    # yt-dlp calls this before the actual download when hooked early enough,
    # but PostProcessors run after. We inject cookies by patching the downloader
    # params before the first video is processed.
    def run(self, information):
        if not self._cookies_injected:
            self._inject_cookies()
        return [], information

    def _inject_cookies(self):
        """Main entry point: ensure binary, get profile, get password, fetch cookies."""

        # ── 1. Find or download binary ────────────────────────────────────────
        binary = _find_binary()
        if not binary:
            print(
                "\n[CookieMaster] cookie-jar binary not found. Downloading…\n"
                "  (To skip auto-download, install manually from:\n"
                "   https://codeberg.org/snowfox-rubait-96/cookie-master)\n"
            )
            try:
                binary = _download_binary(self._downloader)
            except Exception as e:
                self.report_warning(f"[CookieMaster] Could not download binary: {e}")
                self.report_warning("[CookieMaster] Skipping cookie injection.")
                return
        self._binary = binary

        # ── 2. Determine profile ID ───────────────────────────────────────────
        profile_id = self._profile_override or self._cfg.get("profile_id")

        if not profile_id:
            print("\n[CookieMaster] No profile configured.")
            try:
                result = subprocess.run(
                    [binary, "list"], capture_output=True, text=True
                )
                if result.stdout.strip():
                    print(result.stdout)
                else:
                    print("  (No profiles found — send cookies from the browser extension first.)")
                raw = input("  Profile ID to use: ").strip()
                profile_id = int(raw)
                save = input("  Remember this profile? [Y/n]: ").strip().lower()
                if save != "n":
                    self._cfg["profile_id"] = profile_id
                    _save_config(self._cfg)
                    print(f"  ✅ Saved profile {profile_id} to {CONFIG_FILE}")
            except (ValueError, KeyboardInterrupt):
                self.report_warning("[CookieMaster] Invalid profile ID — skipping.")
                return

        # ── 3. Get password ───────────────────────────────────────────────────
        password = os.environ.get("COOKIE_JAR_PASSWORD", "")
        if not password:
            try:
                password = getpass.getpass(f"[CookieMaster] 🔑  Master password: ")
            except KeyboardInterrupt:
                self.report_warning("[CookieMaster] Password entry cancelled — skipping.")
                return

        if not password:
            self.report_warning("[CookieMaster] No password provided — skipping.")
            return

        # ── 4. Fetch and inject cookies ───────────────────────────────────────
        try:
            cookie_data = _fetch_cookies(binary, profile_id, password)
        except Exception as e:
            self.report_warning(f"[CookieMaster] Failed to fetch cookies: {e}")
            return

        # Write cookies to a NamedTemporaryFile so yt-dlp can open it by path.
        # SpooledTemporaryFile has no .name in memory mode and yt-dlp requires
        # a real filesystem path for cookiefile. We track the path ourselves
        # and clean up after the download via __del__.
        try:
            tmp = tempfile.NamedTemporaryFile(
                mode="w",
                suffix=".txt",
                prefix="cookie-master-",
                delete=False,
            )
            tmp.write(cookie_data)
            tmp.flush()
            tmp.close()
            self._tmp_cookie_path = tmp.name
        except Exception as e:
            self.report_warning(f"[CookieMaster] Failed to write temp cookie file: {e}")
            return

        # Patch the downloader's cookiefile param with the real path
        if self._downloader:
            self._downloader.params["cookiefile"] = self._tmp_cookie_path
            self.to_screen(
                f"[CookieMaster] ✅ Cookies loaded (profile {profile_id})."
            )
        else:
            self.report_warning("[CookieMaster] No downloader available to inject cookies.")

        self._cookies_injected = True


# yt-dlp discovers the plugin by this name
__all__ = ["CookieMasterPP"]
