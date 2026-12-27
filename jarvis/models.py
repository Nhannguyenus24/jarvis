"""Downloads of model files. Only `jarvis setup` calls this."""

import hashlib
from pathlib import Path

import httpx


def fetch(url: str, target: Path, sha256: str) -> None:
    """Download a file, and keep it only if it is exactly the expected one."""
    if target.is_file():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(f"{target.name}.part")
    digest = hashlib.sha256()
    with httpx.stream("GET", url, follow_redirects=True, timeout=60) as r, part.open("wb") as f:
        r.raise_for_status()
        for chunk in r.iter_bytes():
            digest.update(chunk)
            f.write(chunk)
    if digest.hexdigest() != sha256:
        part.unlink()
        raise RuntimeError(f"{target.name} is damaged or was changed: checksum mismatch")
    part.replace(target)
