"""Django-compatible PBKDF2-SHA256 password encoding."""

import base64
import binascii
import hashlib
import hmac
import re
import secrets
import string

import click


ITERATIONS = 600_000
MAX_PASSWORD_LENGTH = 4096


def password_parts(encoded: str) -> tuple[int, str, str]:
    parts = encoded.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        raise ValueError("Passwords must use pbkdf2_sha256$iterations$salt$hash.")
    _, rounds, salt, digest = parts
    if not re.fullmatch(r"[1-9][0-9]{0,7}", rounds) or not 1 <= int(rounds) <= 10_000_000:
        raise ValueError("PBKDF2 iterations must be between 1 and 10,000,000.")
    if not re.fullmatch(r"[A-Za-z0-9]{1,128}", salt):
        raise ValueError("PBKDF2 salt must contain 1 to 128 letters or digits.")
    try:
        decoded = base64.b64decode(digest, validate=True)
    except (ValueError, binascii.Error) as error:
        raise ValueError("Invalid PBKDF2 digest.") from error
    if len(decoded) != 32 or base64.b64encode(decoded).decode("ascii") != digest:
        raise ValueError("Invalid PBKDF2 digest.")
    return int(rounds), salt, digest


def hash_password(password: str, *, iterations: int = ITERATIONS) -> str:
    if not password or len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError(f"Passwords must contain 1 to {MAX_PASSWORD_LENGTH} characters.")
    if isinstance(iterations, bool) or not isinstance(iterations, int) or not 1 <= iterations <= 10_000_000:
        raise ValueError("PBKDF2 iterations must be between 1 and 10,000,000.")
    salt = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(22))
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${base64.b64encode(digest).decode('ascii')}"


def verify_password(password: str, encoded: str) -> bool:
    iterations, salt, digest = password_parts(encoded)
    if not password or len(password) > MAX_PASSWORD_LENGTH:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("ascii"), iterations)
    return hmac.compare_digest(base64.b64encode(candidate).decode("ascii"), digest)


@click.command()
@click.option("--password", help="Plaintext password (visible in shell history/process arguments). Omit to prompt securely.")
@click.option("--iterations", type=click.IntRange(ITERATIONS, 10_000_000), default=ITERATIONS, show_default=True)
def main(password: str | None, iterations: int) -> None:
    """Print a password hash for the users YAML file; never store plaintext."""
    if password is None:
        password = click.prompt("Password", hide_input=True, confirmation_prompt=True)
    try:
        click.echo(hash_password(password, iterations=iterations))
    except ValueError as error:
        raise click.ClickException(str(error)) from error


if __name__ == "__main__":
    main()
