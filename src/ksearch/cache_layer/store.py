"""Markdown file store for cache content."""

import hashlib
import os
import tempfile


def hash_url(url: str) -> str:
    """Generate SHA256 hash for URL."""
    return hashlib.sha256(url.encode()).hexdigest()


class CacheStore:
    """Handles cache file path resolution and markdown persistence."""

    def __init__(self, store_dir: str):
        self.store_dir = store_dir
        os.makedirs(store_dir, exist_ok=True)

    def path_for(self, url: str) -> str:
        """Get deterministic cache file path for a URL."""
        return os.path.join(self.store_dir, f"{hash_url(url)}.md")

    def write(self, url: str, content: str) -> str:
        """Write markdown content for a URL and return the cache file path.

        Uses atomic write-to-temp-then-rename to avoid partial files on crash.
        """
        file_path = self.path_for(url)
        fd, tmp_path = tempfile.mkstemp(dir=self.store_dir)
        try:
            with os.fdopen(fd, "w") as f:
                f.write(content)
            os.replace(tmp_path, file_path)
        except BaseException:
            # fd is either closed by the `with` block (fdopen succeeded)
            # or still open if fdopen itself failed. Close if the latter.
            try:
                os.close(fd)
            except OSError:
                pass  # already closed by the with-block
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            raise
        return file_path

    def read(self, file_path: str) -> str:
        """Read markdown content from a file path."""
        with open(file_path) as f:
            return f.read()
