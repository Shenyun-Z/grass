# -*- coding: utf-8 -*-
"""Windows 上部分分词器库打不开非 ASCII 路径，这里把分词器小文件镜像到纯 ASCII 临时目录

背景：sentencepiece 的 C++ 实现直接用 fopen 打开 UTF-8 路径，Windows 下遇到
"生草机" 这类中文目录会直接报 NOT_FOUND；Rust 版 tokenizers 也同理。
处理办法：只把分词器用到的几个小文件复制到 %TEMP%/grass-tokenizer-<tag>-<hash>，
权重仍然从原模型目录读取，这样中文目录下也能正常加载。
"""
from __future__ import annotations

import hashlib
import os
import shutil
import tempfile


def is_ascii(path: str) -> bool:
    """路径是否只含 ASCII 字符"""
    try:
        path.encode("ascii")
        return True
    except UnicodeEncodeError:
        return False


def _prepare_mirror_dir(mirror: str) -> bool:
    """准备镜像目录：必须是自建的真实目录，且尽量收紧到仅本人可访问

    临时目录在多用户机器上可能由他人预先创建同名目录/软链接，
    进而塞进伪造的 tokenizer.json、chat_template.jinja。这里拒绝软链接，
    并把目录权限收到 0700（Windows 上是无害的近似处理）。
    """
    if os.path.islink(mirror):
        return False
    try:
        os.makedirs(mirror, mode=0o700, exist_ok=True)
        if os.path.islink(mirror) or not os.path.isdir(mirror):
            return False
        try:
            os.chmod(mirror, 0o700)
        except OSError:
            pass
    except OSError:
        return False
    return True


def mirrored_dir(model_dir: str, files, tag: str = "tok") -> str:
    """返回可用于加载分词器的目录

    - 模型目录是纯 ASCII：直接返回原目录，不做任何复制
    - 否则把 files 里的小文件复制到临时镜像目录（按目录名做哈希，避免互相覆盖）
    - 复制失败时退回原目录，让加载过程报出更准确的错误
    """
    if is_ascii(os.path.abspath(model_dir)):
        return model_dir
    digest = hashlib.sha1(os.path.abspath(model_dir).encode("utf-8")).hexdigest()[:10]
    mirror = os.path.join(tempfile.gettempdir(), f"grass-tokenizer-{tag}-{digest}")
    try:
        if not _prepare_mirror_dir(mirror):
            return model_dir
        for name in files:
            src = os.path.join(model_dir, name)
            dst = os.path.join(mirror, name)
            # 只接受真实存在的普通文件（软链接解析后必须是文件），避免把目录读成内容
            if not os.path.isfile(src):
                continue
            if not os.path.exists(dst) or os.path.getsize(src) != os.path.getsize(dst):
                shutil.copyfile(src, dst)
    except OSError:
        return model_dir
    return mirror
