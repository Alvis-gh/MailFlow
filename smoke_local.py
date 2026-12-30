"""Exercise a packaged engine with a disposable profile, without network access."""

import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile


def run(exe):
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "测试.sqlite"
        pw = secrets.token_hex(16)

        def client(password, create):
            messages = [
                dict(path="unlock", data=dict(password=password, create=create)),
                dict(path="state"),
            ]
            proc = subprocess.run(
                [str(Path(exe).resolve()), str(db)],
                input="".join(json.dumps(m) + "\n" for m in messages).encode(),
                stdout=subprocess.PIPE,
                check=True,
                timeout=90,
            )
            return [json.loads(line) for line in proc.stdout.splitlines()]

        assert client(pw, True)[1]["value"]["accounts"] == []
        assert "error" in client(pw + "x", False)[0]
        assert client(pw, False)[1]["value"]["owner"] == "本地独立模式"
        print("Local create / wrong password / unlock OK")


if __name__ == "__main__":
    run(sys.argv[1])
