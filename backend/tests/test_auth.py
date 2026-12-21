import pytest
from datetime import date
from pydantic import ValidationError

from app.schemas.auth import RegisterRequest, LoginRequest
from app.core.security import (
    get_password_hash,
    verify_password,
    create_access_token,
    decode_token,
)


def test_password_hashing_and_verification():
    raw_password = "SuperSecretPassword123"
    hashed = get_password_hash(raw_password)
    assert hashed != raw_password
    assert verify_password(raw_password, hashed) is True
    assert verify_password("WrongPassword123", hashed) is False


def test_jwt_token_creation_and_decoding():
    data = {"sub": "user_uuid_123", "email": "patient@example.com"}
    token = create_access_token(data)
    decoded = decode_token(token)
    assert decoded is not None
    assert decoded["sub"] == "user_uuid_123"
    assert decoded["email"] == "patient@example.com"


def test_register_password_validation():
    # Password too short
    with pytest.raises(ValidationError):
        RegisterRequest(
            full_name="John Doe",
            username="johndoe",
            email="john@example.com",
            password="short",
            confirm_password="short",
            date_of_birth=date(1990, 1, 1),
        )

    # Password missing number
    with pytest.raises(ValidationError):
        RegisterRequest(
            full_name="John Doe",
            username="johndoe",
            email="john@example.com",
            password="NoNumberPassword",
            confirm_password="NoNumberPassword",
            date_of_birth=date(1990, 1, 1),
        )

    # Passwords mismatch
    with pytest.raises(ValidationError):
        RegisterRequest(
            full_name="John Doe",
            username="johndoe",
            email="john@example.com",
            password="ValidPassword123",
            confirm_password="DifferentPassword123",
            date_of_birth=date(1990, 1, 1),
        )


@pytest.mark.parametrize("password", ["Abcde1!", "abcdefg1!", "Abcdefgh!", "Abcdefgh1", "Abcdefg1 "])
def test_password_policy(password):
    def register(value):
        return RegisterRequest(full_name="Test",username="example", email="user@example.org",
                               password=value,confirm_password=value,date_of_birth=date(1990,1,1))
    with pytest.raises(ValidationError):
        register(password)
    assert register("Abcdef1!").username == "example"
