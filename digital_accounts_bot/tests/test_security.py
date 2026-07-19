from decimal import Decimal

import pytest
from cryptography.fernet import Fernet

from app.security import CredentialCipher, mask_display_name, parse_money


def test_credentials_are_encrypted_and_decrypted() -> None:
    cipher = CredentialCipher(Fernet.generate_key().decode())
    encrypted = cipher.encrypt("secret@example.com")
    assert encrypted != "secret@example.com"
    assert cipher.decrypt(encrypted) == "secret@example.com"


def test_fingerprint_is_stable_and_product_scoped() -> None:
    cipher = CredentialCipher(Fernet.generate_key().decode())
    assert cipher.fingerprint(1, " User@Example.com ") == cipher.fingerprint(1, "user@example.com")
    assert cipher.fingerprint(1, "user@example.com") != cipher.fingerprint(2, "user@example.com")


@pytest.mark.parametrize(
    ("name", "masked"),
    [
        ("Mohammed", "Moh****d"),
        ("Ali", "A*i"),
        ("AB", "A*"),
        ("A", "*"),
    ],
)
def test_mask_display_name(name: str, masked: str) -> None:
    assert mask_display_name(name) == masked


def test_parse_money_rounds_to_cents() -> None:
    assert parse_money("10.126") == Decimal("10.13")


@pytest.mark.parametrize("value", ["nan", "Infinity", "bad"])
def test_parse_money_rejects_invalid_values(value: str) -> None:
    with pytest.raises(ValueError):
        parse_money(value)
