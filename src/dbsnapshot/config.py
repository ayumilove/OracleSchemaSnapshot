"""连接配置文件读写。

安全设计（README 第 12 章）：
    - 默认不保存密码
    - 可选 AES-GCM 加密保存密码，密钥存放在同名 .key 文件
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from dbsnapshot.collector.connection import OracleConnConfig
from dbsnapshot.errors import DBSnapshotError

_NONCE_LEN = 12


def _key_path(config_path: Path) -> Path:
    return config_path.with_name(config_path.name + ".key")


def _load_or_create_key(key_path: Path) -> bytes:
    if key_path.exists():
        return key_path.read_bytes()
    key = AESGCM.generate_key(bit_length=256)
    key_path.write_bytes(key)
    return key


def save_connection(
    config: OracleConnConfig, path: str | Path, save_password: bool = False
) -> Path:
    """保存连接配置 JSON。save_password=True 时以 AES-GCM 加密保存密码。"""
    path = Path(path)
    data = config.to_dict(include_password=False)
    if save_password and config.password:
        key = _load_or_create_key(_key_path(path))
        nonce = os.urandom(_NONCE_LEN)
        ciphertext = AESGCM(key).encrypt(nonce, config.password.encode("utf-8"), None)
        data["encrypted_password"] = base64.b64encode(nonce + ciphertext).decode("ascii")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_connection(path: str | Path) -> OracleConnConfig:
    """读取连接配置；存在加密密码时自动解密。"""
    path = Path(path)
    if not path.exists():
        raise DBSnapshotError(f"连接配置文件不存在: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))

    encrypted = data.pop("encrypted_password", None)
    if encrypted:
        key_path = _key_path(path)
        if not key_path.exists():
            raise DBSnapshotError(
                f"找不到解密密钥文件 {key_path}，无法解密连接配置中的密码")
        try:
            raw = base64.b64decode(encrypted)
            nonce, ciphertext = raw[:_NONCE_LEN], raw[_NONCE_LEN:]
            password = AESGCM(_load_or_create_key(key_path)).decrypt(nonce, ciphertext, None)
            data["password"] = password.decode("utf-8")
        except Exception as e:
            raise DBSnapshotError(f"解密连接密码失败（密钥不匹配？）: {e}") from e

    return OracleConnConfig.from_dict(data)
