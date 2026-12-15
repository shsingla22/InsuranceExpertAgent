"""Field-level encryption for personal data (AES-256-GCM). Used on the Azure target, where the key
comes from Key Vault. On-prem the same columns are stored in clear and rely on disk encryption."""
import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PREFIX = "enc:v1:"


class FieldCipher:
    def __init__(self, key_b64: str | None):
        self._aes = AESGCM(base64.b64decode(key_b64)) if key_b64 else None

    @property
    def enabled(self):
        return self._aes is not None

    def enc(self, value: str | None, aad: str) -> str | None:
        if value is None or self._aes is None:
            return value
        nonce = os.urandom(12)
        return PREFIX + base64.b64encode(nonce + self._aes.encrypt(nonce, value.encode(), aad.encode())).decode()

    def dec(self, value: str | None, aad: str) -> str | None:
        if value is None or not value.startswith(PREFIX):
            return value
        raw = base64.b64decode(value[len(PREFIX):])
        return self._aes.decrypt(raw[:12], raw[12:], aad.encode()).decode()


def mask(value: str | None) -> str | None:
    if not value:
        return value
    return value[0] + "***" if len(value) < 6 else value[:2] + "***" + value[-2:]
