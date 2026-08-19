"""RDMP 登录密码加密（与 rdmp-pc 前端 aes.js + js-md5 对齐）。"""

import base64
import hashlib
import hmac

from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

_LOGIN_PEPPER = "EHhspDaY@WgN+V4wIGKjLr&NuzGtScr#wFO8qiK7z1k="


def md5_hex_password(plaintext_password: str) -> str:
    return hashlib.md5((plaintext_password or "").encode("utf-8")).hexdigest()


def generate_key_from_login_name(login_name: str) -> str:
    digest = hmac.new(
        (login_name or "").encode("utf-8"),
        _LOGIN_PEPPER.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    return base64.b64encode(digest).decode("ascii")


def _pkcs7_pad(data: bytes, block_size: int = 16) -> bytes:
    pad_len = block_size - (len(data) % block_size)
    return data + bytes([pad_len] * pad_len)


def aes_encrypt_ecb_pkcs7_base64(content: str, base64_key: str) -> str:
    key = base64.b64decode(base64_key)
    if len(key) not in (16, 24, 32):
        raise ValueError(f"AES 密钥长度无效: {len(key)}")
    data = _pkcs7_pad((content or "").encode("utf-8"))
    cipher = Cipher(algorithms.AES(key), modes.ECB(), backend=default_backend())
    encryptor = cipher.encryptor()
    ciphertext = encryptor.update(data) + encryptor.finalize()
    return base64.b64encode(ciphertext).decode("ascii")


def encrypt_password_for_login(login_name: str, plaintext_password: str) -> str:
    login = (login_name or "").strip()
    if not login:
        raise ValueError("用户名不能为空")
    password = (plaintext_password or "").strip()
    md5_str = md5_hex_password(password)
    base64_key = generate_key_from_login_name(login)
    return aes_encrypt_ecb_pkcs7_base64(md5_str, base64_key)
