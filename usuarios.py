"""Cadastro público: validação de entrada nos schemas e persistência transacional."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from database import transacao_escrita
from models import PapelUsuario, Usuario
from schemas import UsuarioCadastro, UsuarioConsulta
from senhas import gerar_hash


def cadastrar_usuario(dados: UsuarioCadastro, session: Session) -> UsuarioConsulta:
    email = str(dados.email)
    # O trabalho de hash ocorre antes do bloqueio de escrita do banco.
    senha_hash = gerar_hash(dados.senha.get_secret_value())
    with transacao_escrita(session):
        existente = session.scalar(select(Usuario.id).where(Usuario.email_normalizado == email.casefold()))
        if existente is not None:
            raise HTTPException(status_code=409, detail="Já existe uma conta com esse e-mail.")
        usuario = Usuario(nome=dados.nome, email=email, email_normalizado=email.casefold(),
                          senha_hash=senha_hash, ativo=True, papel=PapelUsuario.USUARIO)
        session.add(usuario)
        session.flush()
        resposta = UsuarioConsulta.model_validate(usuario)
    return resposta
