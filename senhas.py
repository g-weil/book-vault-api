"""Geração e verificação de hashes, sem salvar ou normalizar a senha original."""
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError


_hasher = PasswordHasher()  # Argon2id com salt aleatório para cada hash.


def validar_senha(senha: str) -> None:
    if not 7 <= len(senha) <= 128 or not senha.strip():
        raise ValueError("Use uma senha de 7 a 128 caracteres; pode ser uma frase.")


def gerar_hash(senha: str) -> str:
    validar_senha(senha)
    return _hasher.hash(senha)


def verificar_senha(senha: str, senha_hash: str | None) -> bool:
    if not senha_hash or not 1 <= len(senha) <= 128:
        return False
    try:
        return _hasher.verify(senha_hash, senha)
    except (VerificationError, InvalidHashError, UnicodeError):
        return False
