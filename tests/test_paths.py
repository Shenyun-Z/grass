# -*- coding: utf-8 -*-
"""模型目录定位测试：源码运行用文件目录，PyInstaller 打包后用 exe 目录"""
import os
import sys

import modelpath


def test_base_dir_source_mode():
    expect = os.path.dirname(os.path.abspath(modelpath.__file__))
    assert modelpath.base_dir() == expect


def test_base_dir_frozen_mode(monkeypatch):
    fake_exe = os.path.join("C:\\", "grass", "grass.exe")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", fake_exe, raising=False)
    assert modelpath.base_dir() == os.path.dirname(os.path.abspath(fake_exe))


def test_env_wins(monkeypatch):
    target = os.path.join("C:\\", "models", "milmmt_model")
    monkeypatch.setenv("GRASS_MODEL_PATH", target)
    assert modelpath.model_dir() == target


def test_existing_dir_preferred(monkeypatch, tmp_path):
    monkeypatch.delenv("GRASS_MODEL_PATH", raising=False)
    monkeypatch.setattr(modelpath, "base_dir", lambda: str(tmp_path))
    (tmp_path / "milmmt_model").mkdir()
    (tmp_path / "milmmt_model" / "config.json").write_text("{}", encoding="utf-8")
    assert modelpath.model_dir().endswith("milmmt_model")


def test_legacy_model_dir_supported(monkeypatch, tmp_path):
    monkeypatch.delenv("GRASS_MODEL_PATH", raising=False)
    monkeypatch.setattr(modelpath, "base_dir", lambda: str(tmp_path))
    (tmp_path / "model").mkdir()
    (tmp_path / "model" / "config.json").write_text("{}", encoding="utf-8")
    assert modelpath.model_dir() == str(tmp_path / "model")


def test_default_dir_when_nothing_found(monkeypatch, tmp_path):
    monkeypatch.delenv("GRASS_MODEL_PATH", raising=False)
    monkeypatch.setattr(modelpath, "base_dir", lambda: str(tmp_path))
    assert modelpath.model_dir() == str(tmp_path / "milmmt_model")


def test_fix_null_streams_noop_outside_frozen(monkeypatch):
    import main
    monkeypatch.delattr(sys, "frozen", raising=False)
    before = sys.stdout
    main._fix_null_streams()
    assert sys.stdout is before


# ===== 分词器镜像加固（v2.1）=====
def test_mirror_refuses_symlink(monkeypatch, tmp_path):
    """临时目录里被他人预先放好的软链接目录不能被当成镜像目录使用"""
    import hashlib
    import pathmirror

    model_dir = tmp_path / "模型"
    model_dir.mkdir()
    (model_dir / "tokenizer.json").write_text("{}", encoding="utf-8")

    fake_tmp = tmp_path / "tmp"
    fake_tmp.mkdir()
    digest = hashlib.sha1(str(model_dir.absolute()).encode("utf-8")).hexdigest()[:10]
    mirror = fake_tmp / f"grass-tokenizer-tok-{digest}"
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    try:
        mirror.symlink_to(elsewhere, target_is_directory=True)
    except (OSError, NotImplementedError):
        import pytest
        pytest.skip("当前平台不支持创建目录软链接")

    monkeypatch.setattr(pathmirror.tempfile, "gettempdir", lambda: str(fake_tmp))
    assert pathmirror.mirrored_dir(str(model_dir), ("tokenizer.json",)) == str(model_dir)
    assert not (elsewhere / "tokenizer.json").exists()


def test_mirror_dir_is_private(monkeypatch, tmp_path):
    import hashlib
    import stat

    import pathmirror

    model_dir = tmp_path / "模型"
    model_dir.mkdir()
    (model_dir / "tokenizer.json").write_text("{}", encoding="utf-8")
    fake_tmp = tmp_path / "tmp"
    fake_tmp.mkdir()
    monkeypatch.setattr(pathmirror.tempfile, "gettempdir", lambda: str(fake_tmp))
    mirror = pathmirror.mirrored_dir(str(model_dir), ("tokenizer.json",))
    digest = hashlib.sha1(str(model_dir.absolute()).encode("utf-8")).hexdigest()[:10]
    assert mirror == str(fake_tmp / f"grass-tokenizer-tok-{digest}")
    if os.name == "posix":
        mode = stat.S_IMODE(os.stat(mirror).st_mode)
        assert mode & 0o077 == 0


def test_version_flag_survives_null_stdout(monkeypatch):
    """--windowed 打包后 sys.stdout 是 None：--version 不能因此崩掉"""
    import main

    class _Sink:
        def __init__(self):
            self.data = ""

        def write(self, s):
            self.data += s

        def flush(self):
            pass

    sink = _Sink()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", os.path.join("C:\\", "grass", "grass.exe"),
                        raising=False)
    monkeypatch.setattr(sys, "stdout", sink)
    monkeypatch.setattr(sys, "argv", ["grass.exe", "--version"])
    assert main.main() == 0
    assert sink.data.strip().startswith("grass v")
