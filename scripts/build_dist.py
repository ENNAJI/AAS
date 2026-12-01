# AAS (à la mémoire de ABI) - développé par ENNAJI Moh (Darkus)
"""Construit le dossier portable dist/AAS (Windows, Linux, macOS) et son archive zip.

Usage : uv run python scripts/build_dist.py [dossier_de_sortie]   (défaut : dist/)
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "packaging"
DIST = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "dist"
OUT = DIST / "AAS"
EXECUTABLE = {"aas.sh", "AAS.command"}


def main() -> None:
    # source unique de la version : __version__ dans src/aas/__init__.py (pyproject.toml : version dynamique)
    version = re.search(r'^__version__ = "([^"]+)"', (ROOT / "src" / "aas" / "__init__.py").read_text(encoding="utf-8"),
                        re.M).group(1)
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "app").mkdir(parents=True)

    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["uv", "build", "--wheel", "--out-dir", tmp], cwd=ROOT, check=True)
        for whl in Path(tmp).glob("aas-*.whl"):
            shutil.copy2(whl, OUT / "app" / whl.name)

    for name in ("aas.sh", "AAS.command"):  # scripts Unix : fins de ligne LF, exécutables
        dst = OUT / name
        dst.write_bytes(PKG.joinpath(name).read_bytes().replace(b"\r\n", b"\n"))
        dst.chmod(0o755)
    # Windows PowerShell 5.1 lit un .ps1 sans BOM en ANSI : BOM UTF-8 obligatoire pour les accents.
    ps1 = PKG.joinpath("aas.ps1").read_text(encoding="utf-8").replace("\r\n", "\n")
    (OUT / "aas.ps1").write_bytes(b"\xef\xbb\xbf" + ps1.replace("\n", "\r\n").encode("utf-8"))
    cmd = PKG.joinpath("aas.cmd").read_text(encoding="ascii").replace("\r\n", "\n")
    (OUT / "aas.cmd").write_bytes(cmd.replace("\n", "\r\n").encode("ascii"))
    lisez = PKG.joinpath("LISEZMOI.md").read_text(encoding="utf-8").replace("{version}", version)
    (OUT / "LISEZMOI.md").write_text(lisez, encoding="utf-8")
    shutil.copy2(PKG / "README-CONNEXION-IA.md", OUT / "README-CONNEXION-IA.md")
    tuto = ROOT / "docs" / "tutoriel" / "Tutoriel_AAS.pdf"
    if tuto.exists():
        shutil.copy2(tuto, OUT / tuto.name)
    # Seul l'exemple fictif part : les manuscrits réels (PDF) restent sur la machine
    (OUT / "exemples").mkdir(exist_ok=True)
    for f in (ROOT / "exemples").glob("*.txt"):
        shutil.copy2(f, OUT / "exemples" / f.name)

    archive = DIST / f"AAS-{version}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(OUT.rglob("*")):
            if f.is_file():
                info = zipfile.ZipInfo.from_file(f, Path("AAS") / f.relative_to(OUT))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = ((0o755 if f.name in EXECUTABLE else 0o644) | 0o100000) << 16
                z.writestr(info, f.read_bytes())
    print(f"Dossier : {OUT}\nArchive : {archive}")

    # Image ISO (test sous Windows : double-clic pour la monter comme un lecteur en lecture seule)
    if shutil.which("xorriso"):
        iso = DIST / f"AAS-{version}.iso"
        iso.unlink(missing_ok=True)
        subprocess.run(["xorriso", "-as", "mkisofs", "-quiet", "-o", str(iso), "-V", f"AAS_{version.replace('.', '_')}",
                        "-iso-level", "3", "-J", "-joliet-long", "-R", str(OUT)], check=True)
        print(f"Image ISO : {iso}")


if __name__ == "__main__":
    main()
