"""Create matching local-only secrets without printing them or replacing existing files."""

import os
import secrets
import shlex
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def configure():
    targets = [ROOT / ".env", ROOT / "backend/.env", ROOT / "frontend/.env.local"]
    if any(path.exists() for path in targets):
        raise SystemExit("Existing environment file found. Preserve it; align BACKEND_API_KEY manually.")
    key = secrets.token_urlsafe(40)
    entries = {
        targets[0]: "BACKEND_API_KEY=" + key + "\nOCR_DEVICE=cpu\n",
        targets[1]: (
            "OCR_API_KEY="
            + key
            + "\nOCR_DEVICE=cpu\n"
            + "PADDLE_PDX_CACHE_HOME="
            + shlex.quote(str(ROOT / ".cache/paddlex"))
            + "\n"
            + "HF_HOME="
            + shlex.quote(str(ROOT / ".cache/huggingface"))
            + "\n"
            + "PADDLE_EXTENSION_DIR="
            + shlex.quote(str(ROOT / ".cache/paddle_extensions"))
            + "\n"
        ),
        targets[2]: "BACKEND_URL=http://127.0.0.1:8000\nBACKEND_API_KEY=" + key + "\n",
    }
    for path, content in entries.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as handle:
            handle.write(content)
    print("Created .env, backend/.env and frontend/.env.local (mode 0600). No secrets displayed.")


if __name__ == "__main__":
    configure()
