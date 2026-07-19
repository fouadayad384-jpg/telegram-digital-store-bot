import base64
import time

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

pytest.importorskip("httpx")

from app.binance_pay import BinanceWebhookError, verify_rsa_webhook_signature


def _fixture() -> tuple[bytes, str, str, str, str]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = (
        private_key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    body = b'{"bizType":"PAY","bizStatus":"PAY_SUCCESS"}'
    timestamp = str(int(time.time() * 1000))
    nonce = "a" * 32
    payload = timestamp.encode() + b"\n" + nonce.encode() + b"\n" + body + b"\n"
    signature = private_key.sign(payload, padding.PKCS1v15(), hashes.SHA256())
    return body, timestamp, nonce, base64.b64encode(signature).decode(), public_key


def test_valid_rsa_signature() -> None:
    verify_rsa_webhook_signature(*_fixture())


def test_tampered_body_is_rejected() -> None:
    body, timestamp, nonce, signature, public_key = _fixture()
    with pytest.raises(BinanceWebhookError):
        verify_rsa_webhook_signature(body + b"x", timestamp, nonce, signature, public_key)
