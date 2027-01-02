# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

import importlib.util
import json
import zipfile
from pathlib import Path
from types import ModuleType

import pytest


def load_script() -> ModuleType:
    path = Path(__file__).parent.parent / "scripts" / "build_zip.py"
    spec = importlib.util.spec_from_file_location("build_zip", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_zip = load_script()


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    files = {
        "plugin.json": '{"name": "ORIGAMI"}',
        "package.json": json.dumps({"name": "origami", "version": "1.2.3"}),
        "main.py": "",
        "LICENSE": "GPL",
        "README.md": "",
        "README.ru.md": "",
        "THIRD_PARTY_NOTICES.md": "",
        "dist/index.js": "",
        "bin/rumble.bpf.o": "",
        "bin/lv2/lsp-plugins.lv2/manifest.ttl": "",
        "bin/lv2/lsp-plugins.lv2/lsp-plugins-lv2.so": "",
        "bin/lv2/lsp-plugins.lv2/mb_compressor_stereo.ttl": "",
        "bin/lv2/lsp-plugins.lv2/limiter_stereo.ttl": "",
        "bin/lv2/lsp-plugins.lv2/autogain_stereo.ttl": "",
        "bin/lv2/lsp-plugins.lv2/para_equalizer_x16_lr.ttl": "",
        "assets/audio/balanced.irs": "",
        "assets/audio/detailed.irs": "",
        "assets/audio/warm.irs": "",
        "bin/vkbasalt/lib64/libvkbasalt.so": "",
        "bin/vkbasalt/lib32/libvkbasalt.so": "",
        "bin/vkbasalt/BUILD": "",
        "bpf/rumble.bpf.c": "",
        "py_modules/origami/__init__.py": "",
        "py_modules/origami/app.py": "",
        "py_modules/origami/__pycache__/app.cpython-314.pyc": "",
        "src/index.tsx": "",
    }
    for name, content in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(content, encoding="utf-8")
    return root


def test_archive_has_one_folder_with_plugin_files_only(project: Path, tmp_path: Path) -> None:
    archive = build_zip.build(project, tmp_path / "out")

    assert archive.name == "ORIGAMI.zip"
    with zipfile.ZipFile(archive) as zf:
        assert zf.namelist() == [
            "Origami/LICENSE",
            "Origami/README.md",
            "Origami/README.ru.md",
            "Origami/THIRD_PARTY_NOTICES.md",
            "Origami/assets/audio/balanced.irs",
            "Origami/assets/audio/detailed.irs",
            "Origami/assets/audio/warm.irs",
            "Origami/bin/lv2/lsp-plugins.lv2/autogain_stereo.ttl",
            "Origami/bin/lv2/lsp-plugins.lv2/limiter_stereo.ttl",
            "Origami/bin/lv2/lsp-plugins.lv2/lsp-plugins-lv2.so",
            "Origami/bin/lv2/lsp-plugins.lv2/manifest.ttl",
            "Origami/bin/lv2/lsp-plugins.lv2/mb_compressor_stereo.ttl",
            "Origami/bin/lv2/lsp-plugins.lv2/para_equalizer_x16_lr.ttl",
            "Origami/bin/rumble.bpf.o",
            "Origami/bin/vkbasalt/lib32/libvkbasalt.so",
            "Origami/bin/vkbasalt/lib64/libvkbasalt.so",
            "Origami/dist/index.js",
            "Origami/main.py",
            "Origami/package.json",
            "Origami/plugin.json",
            "Origami/py_modules/origami/__init__.py",
            "Origami/py_modules/origami/app.py",
        ]


def test_archive_is_reproducible(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1793000000")
    first = build_zip.build(project, tmp_path / "a").read_bytes()
    (project / "main.py").touch()
    second = build_zip.build(project, tmp_path / "b").read_bytes()

    assert first == second


def test_checksum_file(project: Path, tmp_path: Path) -> None:
    archive = build_zip.build(project, tmp_path / "out")
    checksum = archive.with_name("ORIGAMI.zip.sha256").read_text(encoding="utf-8")

    assert checksum.endswith("  ORIGAMI.zip\n")
    assert len(checksum.split()[0]) == 64


def test_missing_bundle_is_reported(project: Path, tmp_path: Path) -> None:
    (project / "dist/index.js").unlink()

    with pytest.raises(FileNotFoundError, match=r"dist/index\.js"):
        build_zip.build(project, tmp_path / "out")
