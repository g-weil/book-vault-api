"""Ativação administrativa única, pelo terminal local; não é uma rota pública."""
import getpass
import sys
import warnings

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from database import engine, transacao_escrita
from models import PapelUsuario, Usuario
from senhas import gerar_hash, verificar_senha


def ativar_administrador(conexao, email: str, senha: str) -> None:
    email_normalizado = email.strip().casefold()
    if not email_normalizado:
        raise ValueError("Informe o e-mail da conta administrativa já preparada.")
    # Calcular fora da transação evita segurar o bloqueio durante o hash.
    senha_hash = gerar_hash(senha)
    if not verificar_senha(senha, senha_hash):
        raise ValueError("Não foi possível validar o hash; nenhuma alteração foi feita.")
    with Session(conexao) as session, transacao_escrita(session):
        usuario = session.scalar(select(Usuario).where(Usuario.email_normalizado == email_normalizado))
        if usuario is None or usuario.papel != PapelUsuario.ADMINISTRADOR:
            raise ValueError("Conta administrativa preparada não encontrada.")
        if usuario.ativo or usuario.senha_hash is not None:
            raise ValueError("Conta já ativada ou com senha definida. Este comando não redefine senhas.")
        usuario.senha_hash = senha_hash
        usuario.ativo = True


def main() -> int:
    if engine.dialect.name != "postgresql":
        print("Use o contêiner da aplicação conectado ao PostgreSQL (consulte docs/USUARIOS.md).", file=sys.stderr)
        return 1
    if not sys.stdin.isatty():
        print("Execute em um terminal interativo, sem redirecionar a senha.", file=sys.stderr)
        return 1
    try:
        email = input("E-mail da sua conta administrativa: ")
        # Se não puder ocultar a entrada, interromper em vez de exibir a senha.
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            senha = getpass.getpass("Nova senha (7 a 128 caracteres): ")
            confirmacao = getpass.getpass("Repita a senha: ")
        if senha != confirmacao:
            raise ValueError("As senhas não coincidem. Nenhuma alteração foi feita.")
        ativar_administrador(engine, email, senha)
    except (EOFError, KeyboardInterrupt):
        print("\nAtivação cancelada.", file=sys.stderr)
        return 1
    except getpass.GetPassWarning:
        print("Não foi possível ocultar a senha. Use um terminal local interativo.", file=sys.stderr)
        return 1
    except ValueError as erro:
        print(str(erro), file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print("Falha no banco. A transação foi desfeita; confira a conexão e as tabelas.", file=sys.stderr)
        return 1
    print("Conta ativada. Somente o hash foi armazenado; login e proteção das rotas ainda estão pendentes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
