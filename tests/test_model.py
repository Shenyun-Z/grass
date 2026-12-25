# -*- coding: utf-8 -*-
"""MiLMMT-46 模型适配与语言表测试：不加载模型、不需要 torch"""
import os

import pytest

import langdata
import languages
import milmmt


# ===== 语言表 =====
def test_language_names_official():
    # 提示词里的语言名必须和官方模型卡逐字一致
    assert langdata.LANGS["中文"] == "Chinese (Simplified)"
    assert langdata.LANGS["繁体中文"] == "Chinese (Traditional)"
    assert langdata.LANGS["粤语"] == "Cantonese"
    assert len(set(langdata.LANGS.values())) == 46
    # 官方 46 语种里没有这些
    for missing in ("藏语", "维吾尔语", "蒙古语", "乌克兰语"):
        assert missing not in langdata.LANGS


def test_lang_name_lookup():
    assert milmmt.lang_name("中文") == "Chinese (Simplified)"
    assert milmmt.lang_name("chinese (simplified)") == "Chinese (Simplified)"
    assert milmmt.lang_name("English") == "English"
    assert milmmt.lang_name("藏语") is None


def test_resolve_language():
    assert languages.resolve("中") == "中文"
    assert languages.resolve("英语") == "英语"
    assert languages.resolve("English") == "英语"
    assert languages.resolve("不存在的语言") is None
    assert languages.resolve("藏语") is None
    assert languages.code("中文") == "Chinese (Simplified)"
    assert languages.is_supported("粤语") is True


def test_language_groups_and_presets_cover_only_supported():
    assert languages.LANG_GROUPS
    for _, group in languages.LANG_GROUPS:
        for name in group:
            assert name in languages.LANG_MAP
    for preset, names in languages.PRESETS.items():
        if names is not None:
            for name in names:
                assert name in languages.LANG_MAP
    assert all(x in languages.LANG_MAP for x in languages.DEFAULT_PIVOT_LANGS)


# ===== 提示词与输出清理 =====
def test_prompt_format():
    prompt = milmmt.build_prompt("我爱机器翻译", "中文", "英语")
    assert prompt == ("Translate this from Chinese (Simplified) to English:\n"
                      "Chinese (Simplified): 我爱机器翻译\n"
                      "English:")
    with pytest.raises(ValueError):
        milmmt.build_prompt("文本", "中文", "藏语")


def test_clean_output():
    assert milmmt.clean_output("  I love machine translation.\n\nHope it helps.") == \
        "I love machine translation."
    assert milmmt.clean_output("English: I love machine translation.") == \
        "I love machine translation."
    assert milmmt.clean_output("“我爱机器翻译”") == "我爱机器翻译"
    assert milmmt.clean_output("") == ""


# ===== 非 ASCII 路径下的分词器镜像 =====
def test_tokenizer_dir_passthrough_ascii(tmp_path):
    assert milmmt.tokenizer_dir(str(tmp_path)) == str(tmp_path)


def test_tokenizer_dir_mirrors_chinese_path(tmp_path):
    model_dir = tmp_path / "模型"
    model_dir.mkdir()
    for name in milmmt.TOKENIZER_FILES:
        (model_dir / name).write_text("x", encoding="utf-8")
    mirror = milmmt.tokenizer_dir(str(model_dir))
    assert mirror != str(model_dir)
    assert mirror.isascii()
    for name in milmmt.TOKENIZER_FILES:
        assert os.path.exists(os.path.join(mirror, name))


# ===== 权重格式（v2.1：有 safetensors 就不许回落到 pickle）=====
def test_weights_kwargs_prefers_safetensors(tmp_path):
    assert milmmt.has_safetensors(str(tmp_path)) is False
    assert milmmt.weights_kwargs(str(tmp_path)) == {}
    (tmp_path / "model.safetensors").write_bytes(b"")
    assert milmmt.has_safetensors(str(tmp_path)) is True
    assert milmmt.weights_kwargs(str(tmp_path)) == {"use_safetensors": True}
    assert milmmt.has_safetensors(str(tmp_path / "missing")) is False


class _FakeTokenizer:
    @staticmethod
    def from_pretrained(path, **kwargs):
        return object()


class _FakeModel:
    @staticmethod
    def from_pretrained(path, **kwargs):
        _FakeModel.calls.append(kwargs)

        class _M:
            def to(self, device):
                return self

            def eval(self):
                return self

        return _M()

    calls = []


def test_get_model_forces_safetensors_when_present(monkeypatch, tmp_path):
    """目录里有 .safetensors 时，from_pretrained 必须收到 use_safetensors=True"""
    model_dir = tmp_path / "m"
    model_dir.mkdir()
    (model_dir / "model.safetensors").write_bytes(b"")

    monkeypatch.setattr(milmmt, "_MODEL_PATH", str(model_dir))
    monkeypatch.setattr(milmmt, "_MODEL", None)
    monkeypatch.setattr(milmmt, "_TOKENIZER", None)
    monkeypatch.setattr(milmmt, "tokenizer_dir", lambda path: str(path))
    monkeypatch.setattr(milmmt, "transformers", lambda: (_FakeTokenizer, _FakeModel))
    monkeypatch.setattr(milmmt, "_dtype", lambda device: None)
    _FakeModel.calls.clear()

    milmmt.get_model("cpu")
    assert _FakeModel.calls and _FakeModel.calls[0]["use_safetensors"] is True
    assert _FakeModel.calls[0]["local_files_only"] is True


# ===== 推理精度选择（低内存 CPU 自动 bfloat16 / GRASS_DTYPE 覆盖）=====
class _FakeCuda:
    @staticmethod
    def is_bf16_supported():
        return True


class _FakeTorch:
    float32 = "float32"
    float16 = "float16"
    bfloat16 = "bfloat16"
    cuda = _FakeCuda()


def test_dtype_auto_cpu_follows_available_memory(monkeypatch):
    """CPU 默认 auto：可用内存不足时用 bfloat16，充足时用 float32"""
    monkeypatch.delenv("GRASS_DTYPE", raising=False)
    monkeypatch.setattr(milmmt, "torch", lambda: _FakeTorch)
    monkeypatch.setattr(milmmt, "available_memory_mb", lambda: 3000)
    assert milmmt._dtype("cpu") == "bfloat16"
    monkeypatch.setattr(milmmt, "available_memory_mb", lambda: 16000)
    assert milmmt._dtype("cpu") == "float32"
    monkeypatch.setattr(milmmt, "available_memory_mb", lambda: None)
    assert milmmt._dtype("cpu") == "float32"


def test_dtype_env_override(monkeypatch):
    monkeypatch.setattr(milmmt, "torch", lambda: _FakeTorch)
    monkeypatch.setattr(milmmt, "available_memory_mb", lambda: 1000)
    for raw, expected in [("float32", "float32"), ("fp32", "float32"),
                          ("bfloat16", "bfloat16"), ("bf16", "bfloat16"),
                          ("float16", "float16"), ("auto", "bfloat16"),
                          ("", "bfloat16")]:
        monkeypatch.setenv("GRASS_DTYPE", raw)
        assert milmmt._dtype("cpu") == expected


def test_dtype_rejects_unknown(monkeypatch):
    monkeypatch.setenv("GRASS_DTYPE", "fp8")
    with pytest.raises(ValueError, match="GRASS_DTYPE"):
        milmmt.dtype_choice()


def test_available_memory_mb_positive_or_none():
    value = milmmt.available_memory_mb()
    assert value is None or value > 0


def test_clean_output_strips_only_language_labels():
    """只有真正的语言标签才去掉；译文本身的 "Note:" / "Warning:" 不能被误删"""
    assert milmmt.clean_output("Note: The meeting will be held tomorrow.") == \
        "Note: The meeting will be held tomorrow."
    assert milmmt.clean_output("Warning: High voltage danger, do not approach.") == \
        "Warning: High voltage danger, do not approach."
    assert milmmt.clean_output("English: I love it.") == "I love it."
    assert milmmt.clean_output("Chinese (Simplified): 你好") == "你好"
    assert milmmt.clean_output("French: “Bonjour”") == "Bonjour"
