"""API-key encryption at rest (Fernet AEAD from ``cryptography``).

Master-key resolution order:
1. ``SURVEYFLOW_MASTER_KEY`` env var — a Fernet key (urlsafe-base64 32 bytes)
   or any passphrase (derived via SHA-256; a real Fernet key is preferred).
2. ``SURVEYFLOW_MASTER_KEY_FILE`` env var — path to a file holding the key.
3. ``<data_dir>/.master_key`` — auto-generated on first encrypt, mode 0600,
   never committed (``data/`` and ``.master_key`` are git-ignored).

Ciphertext is stored with an ``enc:v1:`` prefix so legacy plaintext rows can
be detected and migrated. Decrypting with a missing/wrong master key raises
:class:`MasterKeyError` with an actionable message — never silently returns
empty/garbage, and never includes key material in the message.
"""
from __future__ import annotations

import base64
import hashlib
import os
import stat
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

PREFIX = "enc:v1:"
ENV_KEY = "SURVEYFLOW_MASTER_KEY"
ENV_KEY_FILE = "SURVEYFLOW_MASTER_KEY_FILE"
KEY_FILENAME = ".master_key"


class MasterKeyError(RuntimeError):
    """Master key missing or does not match the stored ciphertext."""


def _fernet_from_material(material: str) -> Fernet:
    material = material.strip()
    try:
        return Fernet(material.encode())
    except (ValueError, TypeError):
        # Passphrase: derive a 32-byte key. Documented behaviour; operators
        # are steered to a generated Fernet key in docs/DEPLOYMENT.md.
        digest = hashlib.sha256(material.encode()).digest()
        return Fernet(base64.urlsafe_b64encode(digest))


class SecretBox:
    """Encrypt/decrypt small secrets (model API keys) for DB storage."""

    def __init__(self, data_dir: str | Path):
        self.data_dir = Path(data_dir)
        self._env_key = os.environ.get(ENV_KEY) or None
        key_file = os.environ.get(ENV_KEY_FILE)
        self.key_path = Path(key_file) if key_file else self.data_dir / KEY_FILENAME
        self._cached: Fernet | None = None

    # -- key resolution ---------------------------------------------------
    def _load_existing(self) -> Fernet | None:
        if self._cached is not None:
            return self._cached
        if self._env_key:
            self._cached = _fernet_from_material(self._env_key)
        elif self.key_path.is_file():
            material = self.key_path.read_text(encoding="utf-8").strip()
            if not material:
                raise MasterKeyError(
                    f"主密钥文件为空: {self.key_path}；请恢复原密钥文件或设置 {ENV_KEY}")
            self._cached = _fernet_from_material(material)
        return self._cached

    def _load_or_create(self) -> Fernet:
        fernet = self._load_existing()
        if fernet is not None:
            return fernet
        self.key_path.parent.mkdir(parents=True, exist_ok=True)
        key = Fernet.generate_key()
        try:
            fd = os.open(self.key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:  # another process won the race; use its key
            return self._load_existing() or self._load_or_create()
        with os.fdopen(fd, "wb") as fh:
            fh.write(key + b"\n")
        os.chmod(self.key_path, stat.S_IRUSR | stat.S_IWUSR)  # 0600
        self._cached = Fernet(key)
        return self._cached

    @property
    def key_source(self) -> str:
        if self._env_key:
            return f"env:{ENV_KEY}"
        if self.key_path.is_file():
            return f"file:{self.key_path}"
        return "none (will auto-generate on first encrypt)"

    # -- encrypt / decrypt --------------------------------------------------
    @staticmethod
    def is_encrypted(value: str | None) -> bool:
        return bool(value) and value.startswith(PREFIX)

    def encrypt(self, plaintext: str) -> str:
        token = self._load_or_create().encrypt(plaintext.encode()).decode()
        return PREFIX + token

    def decrypt(self, stored: str) -> str:
        """Decrypt ``enc:v1:`` value; legacy plaintext is returned as-is
        (callers migrate it via :meth:`migrate_value`)."""
        if not self.is_encrypted(stored):
            return stored
        fernet = self._load_existing()
        if fernet is None:
            raise MasterKeyError(
                "数据库中存在加密的 API Key，但找不到主密钥：请设置环境变量 "
                f"{ENV_KEY}，或恢复密钥文件 {self.key_path} 后重启")
        try:
            return fernet.decrypt(stored[len(PREFIX):].encode()).decode()
        except InvalidToken as exc:
            raise MasterKeyError(
                "主密钥与已存密文不匹配，无法解密 API Key：请确认 "
                f"{ENV_KEY} / 密钥文件 {self.key_path} 与加密时一致；"
                "若密钥已丢失，只能删除对应模型配置并重新录入 Key") from exc

    def migrate_value(self, stored: str | None) -> str | None:
        """Return encrypted form; ``None``/empty/encrypted pass through."""
        if not stored or self.is_encrypted(stored):
            return stored
        return self.encrypt(stored)
