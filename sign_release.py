"""Sign verified release artifacts locally. Neither publish nor upload credentials."""

import argparse
from pathlib import Path
import json
import subprocess
import tarfile
from urllib.parse import quote

parser = argparse.ArgumentParser()
parser.add_argument("directory", type=Path)
parser.add_argument("--key", type=Path, required=True)
parser.add_argument("--notes", type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parent
config = json.loads((root / "src-tauri/tauri.conf.json").read_text())
version = config["version"]
if (
    Path(str(args.key) + ".pub").read_text().strip()
    != config["plugins"]["updater"]["pubkey"]
):
    raise SystemExit("Signing key does not match the bundled public key")
if args.key.resolve().is_relative_to(root) or args.directory.resolve().is_relative_to(
    root
):
    raise SystemExit("Store the key and artifacts outside the repository")
platforms = {
    "darwin-aarch64": "MailFlow_macOS-arm64.app.tar.gz",
    "darwin-x86_64": "MailFlow_macOS-x64.app.tar.gz",
    "windows-x86_64-nsis": f"MailFlow_{version}_x64-setup.exe",
    "windows-x86_64-msi": f"MailFlow_{version}_x64_en-US.msi",
    "linux-x86_64-appimage": f"MailFlow_{version}_amd64.AppImage",
    "linux-x86_64-deb": f"MailFlow_{version}_amd64.deb",
    "linux-x86_64-rpm": f"MailFlow-{version}-1.x86_64.rpm",
}
manifest = dict(version=version, notes=args.notes.read_text().strip(), platforms={})
for name in platforms.values():
    if not (args.directory / name).is_file():
        raise SystemExit("Missing " + name)
    if name.endswith(".app.tar.gz"):
        # AppleDouble entries outside the app break the updater's root stripping.
        with tarfile.open(args.directory / name, "r:gz") as archive:
            entries = archive.getnames()
            if "MailFlow.app/Contents/MacOS/mailflow" not in entries or any(
                (entry != "MailFlow.app" and not entry.startswith("MailFlow.app/"))
                or any(part.startswith("._") or part == ".." for part in Path(entry).parts)
                for entry in entries
            ):
                raise SystemExit("Invalid Mac update archive: " + name)
for target, name in platforms.items():
    path = args.directory / name
    subprocess.run(
        [
            "node",
            str(root / "node_modules/@tauri-apps/cli/tauri.js"),
            "signer",
            "sign",
            "--app-version",
            version,
            "-f",
            str(args.key),
            str(path),
        ],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    manifest["platforms"][target] = dict(
        url=f"https://github.com/Alvis-gh/MailFlow/releases/download/v{version}/"
        + quote(name),
        signature=Path(str(path) + ".sig").read_text().strip(),
    )
(args.directory / "latest.json").write_text(
    json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
)
