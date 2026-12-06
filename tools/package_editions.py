"""Make the three program packages from ONE server build (run by build_package.bat).

    package_editions.py <built exe>      e.g. build\\bin\\csi-mcp-server.exe

For each program: dist\\<Package>\\ with <program>-mcp-server.exe (the same build, renamed: the exe takes its program
from its name, see server/edition.py), install.bat / uninstall.bat, INSTALL.txt, ACTIONS.md of that edition,
README.md, CHANGELOG.md, LICENSE.md; then dist\\<Package>.zip.
"""
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "tools"))
import catalog  # noqa: E402
import edition  # noqa: E402
from gen_docs import actions_markdown  # noqa: E402
from safety import staged_file  # noqa: E402

MIN = {"ETABS": "ETABS 18", "SAP2000": "SAP2000 21", "SAFE": "SAFE 20"}


# CSI's published values: never in the source zip (kept as a guard; the verification on CSI's examples was removed
# on 30 Nov 2026)
LOCAL_ONLY = ("expected_v1.py", "expected_v3.py", "expected_v4s.py", "expected_v6.json")


def source_archive(dist: Path) -> None:
    patterns = (".gitignore", "README.md", "CHANGELOG.md", "LICENSE.md", "ROADMAP.md", "build_package.bat",
                "setup_server.bat", "publish_to_github.bat", "package/*.bat", "package/INSTALL.txt",
                "server/*.py", "server/requirements.txt", "server/requirements.lock", "server/programs/*.py",
                "tools/*.py", "tools/*.bat",
                "docs/*.md", "docs/api/*.json", "docs/api/methods.csv", "docs/api/coverage.csv", "tests/*.py", "tests/*.bat")
    with staged_file(dist / "CsiMcp-source.zip", overwrite=True) as tmp:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as archive:
            for pattern in patterns:
                for path in sorted(ROOT.glob(pattern)):
                    if path.is_file() and not path.is_symlink() and path.name not in LOCAL_ONLY:
                        archive.write(path, "csi-mcp/" + path.relative_to(ROOT).as_posix())


def main(built: str) -> int:
    exe = Path(built)
    if not exe.is_file():
        print("built exe not found:", exe)
        return 1
    dist = ROOT / "dist"
    for prog in edition.ALL:
        pkg = edition.PACKAGE[prog]
        out = dist / pkg
        out.mkdir(parents=True, exist_ok=True)
        with staged_file(out / edition.EXE[prog], overwrite=True) as tmp:
            shutil.copy2(exe, tmp)
        for f in ("install.bat", "uninstall.bat"):
            shutil.copy2(ROOT / "package" / f, out / f)
        for f in ("README.md", "CHANGELOG.md", "LICENSE.md"):
            shutil.copy2(ROOT / f, out / f)
        text = (ROOT / "package" / "INSTALL.txt").read_text(encoding="utf-8")
        for k, v in {"{PROGRAM}": prog, "{VERSION}": catalog.SERVER_VERSION, "{PACKAGE}": pkg,
                     "{NAME}": prog.lower(), "{EXE}": edition.EXE[prog], "{MIN}": MIN[prog],
                     "{REGISTER}": f"Register{prog}.exe"}.items():
            text = text.replace(k, v)
        (out / "INSTALL.txt").write_text(text, encoding="utf-8")
        edition.force(prog)
        (out / "ACTIONS.md").write_text(actions_markdown(), encoding="utf-8")
        edition.force(None)
        zpath = dist / f"{pkg}.zip"
        files = (edition.EXE[prog], "install.bat", "uninstall.bat", "README.md", "CHANGELOG.md", "LICENSE.md",
                 "INSTALL.txt", "ACTIONS.md")
        with staged_file(zpath, overwrite=True) as tmp:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
                for filename in files:
                    z.write(out / filename, filename)
        print(f"{pkg}: {zpath.name} {zpath.stat().st_size / 1e6:.1f} MB")
    source_archive(dist)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "build" / "bin" / "csi-mcp-server.exe")))
