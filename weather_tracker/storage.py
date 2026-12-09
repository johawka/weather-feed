"""Publish complete JSON files even when multiple processes write them."""

import json
import stat
from pathlib import Path
from tempfile import TemporaryDirectory


def write_json_atomic(path, payload, *, private=True, **json_options):
    with TemporaryDirectory(dir=path.parent, prefix=".weather-write-") as directory:
        temporary = Path(directory) / path.name
        with temporary.open("w", encoding="utf-8") as stream:
            if private:
                temporary.chmod(0o600)
            else:
                try:
                    mode = stat.S_IMODE(path.stat().st_mode)
                except FileNotFoundError:
                    pass  # A new export uses the process umask.
                else:
                    temporary.chmod(mode)
            json.dump(payload, stream, **json_options)
            stream.write("\n")
        temporary.replace(path)
