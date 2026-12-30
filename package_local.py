"""Build the private email subprocess for the host target."""

from pathlib import Path
import subprocess
import sys

triple = next(
    line.split()[1]
    for line in subprocess.check_output(["rustc", "-vV"], text=True).splitlines()
    if line.startswith("host:")
)
root = Path("src-tauri/target/mail-engine")
root.mkdir(parents=True, exist_ok=True)
subprocess.run(
    [
        sys.executable,
        "-m",
        "PyInstaller",
        "--clean",
        "--noconfirm",
        "--onefile",
        "--distpath",
        "src-tauri/binaries",
        "--workpath",
        str(root),
        "--specpath",
        str(root),
        "--name",
        "mailflow-engine-" + triple,
        "--collect-all",
        "psycopg_binary",
        "--hidden-import",
        "psycopg_binary._psycopg",
        "--hidden-import",
        "psycopg_binary.pq",
        "--exclude-module",
        "tkinter",
        "--exclude-module",
        "IPython",
        str(Path("local_mail.py").resolve()),
    ],
    check=True,
)
