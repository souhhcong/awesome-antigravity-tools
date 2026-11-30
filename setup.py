from __future__ import annotations

import shutil
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py as _build_py


REPO_ROOT = Path(__file__).resolve().parent
PACKAGE_NAME = "awesome_antigravity_tools"
BUNDLED_FILES: tuple[tuple[str, str], ...] = (
    ("data/tools.json", "tools.json"),
    ("data/health_snapshot.json", "health_snapshot.json"),
    ("data/exclusions.json", "exclusions.json"),
    ("docs/llms.txt", "llms.txt"),
)


def resolve_bundled_targets(
    repo_root: Path,
    build_lib: Path,
    *,
    package_name: str = PACKAGE_NAME,
    bundled_files: tuple[tuple[str, str], ...] = BUNDLED_FILES,
) -> list[tuple[Path, Path]]:
    """Resolve source->dest pairs for wheel bundling, failing fast if any source is missing."""
    dest_dir = build_lib / package_name / "_bundled"
    pairs: list[tuple[Path, Path]] = []
    missing: list[Path] = []
    for rel_src, dst_name in bundled_files:
        src = repo_root / rel_src
        if not src.is_file():
            missing.append(src)
        else:
            pairs.append((src, dest_dir / dst_name))
    if missing:
        missing_str = ", ".join(str(p) for p in missing)
        raise FileNotFoundError(
            f"Missing required bundled data file(s) for wheel build: {missing_str}"
        )
    return pairs


class BuildPyWithBundledData(_build_py):
    """Copy canonical catalog & telemetry data into awesome_antigravity_tools/_bundled during wheel builds."""

    def _bundled_targets(self) -> list[tuple[Path, Path]]:
        if getattr(self, "editable_mode", False):
            return []
        if not self.build_lib:
            return []
        build_lib = Path(self.build_lib).resolve()
        if build_lib == REPO_ROOT.resolve():
            return []
        return resolve_bundled_targets(REPO_ROOT, Path(self.build_lib))

    def run(self) -> None:
        super().run()
        targets = self._bundled_targets()
        if not targets:
            return
        dest_dir = targets[0][1].parent
        dest_dir.mkdir(parents=True, exist_ok=True)
        for src, dst in targets:
            shutil.copy2(src, dst)

    def get_outputs(self, include_bytecode: int = 1) -> list[str]:
        outputs = list(super().get_outputs(include_bytecode=include_bytecode))
        for _src, dst in self._bundled_targets():
            dst_str = str(dst)
            if dst_str not in outputs:
                outputs.append(dst_str)
        return outputs


if __name__ == "__main__":
    setup(cmdclass={"build_py": BuildPyWithBundledData})
