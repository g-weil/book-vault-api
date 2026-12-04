"""Sessões opacas de 24 horas ou 30 dias; o cookie original nunca é salvo no banco."""
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import hmac
import os
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from database import obter_sessao, transacao_escrita
from models import PapelUsuario, SessaoUsuario, Usuario
from schemas import SessaoConsulta, UsuarioSessaoConsulta, UsuarioLogin
from senhas import gerar_hash, verificar_senha
from limites import RESPOSTA_LIMITE
from limpar_sessoes import limpar_sessoes_expiradas


router = APIRouter(prefix="/auth", tags=["Autenticação"])
COOKIE = "book_vault_sessao"
DURACAO = timedelta(hours=24)
DURACAO_ESTENDIDA = timedelta(days=30)


def resumo_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def csrf_da_sessao(token: str) -> str:
    # O token CSRF pode ser recuperado após recarregar a página sem expor o cookie.
    return hmac.new(token.encode(), b"book-vault-csrf-v1", hashlib.sha256).hexdigest()


def agora() -> datetime:
    return datetime.now(timezone.utc)


def em_utc(data: datetime) -> datetime:
    # SQLite não preserva o fuso; os valores gravados pela aplicação são UTC.
    return data.replace(tzinfo=timezone.utc) if data.tzinfo is None else data.astimezone(timezone.utc)


def conferir_origem(request: Request) -> None:
    origem = request.headers.get("origin")
    esperada = os.environ.get("BOOK_VAULT_PUBLIC_ORIGIN") or str(request.base_url).rstrip("/")
    if origem is not None and origem != esperada:
        raise HTTPException(403, "Origem da requisição não permitida.")
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Requisição de outro site não permitida.")


def cookie_seguro(request: Request) -> bool:
    return (os.environ.get("BOOK_VAULT_COOKIE_SECURE", "").lower() == "true"
            or os.environ.get("BOOK_VAULT_PUBLIC_ORIGIN", "").startswith("https://")
            or request.url.scheme == "https")


@lru_cache(maxsize=1)
def hash_ficticio() -> str:
    # Executa a verificação mesmo para e-mails ausentes ou contas sem senha.
    return gerar_hash(secrets.token_urlsafe(32))


def sessao_atual(request: Request, session: Session) -> tuple[SessaoUsuario, Usuario, str]:
    token = request.cookies.get(COOKIE, "")
    if len(token) != 43:
        raise HTTPException(401, "Faça login para continuar.")
    registro = session.scalar(select(SessaoUsuario).where(SessaoUsuario.token_hash == resumo_token(token)))
    if registro is None or em_utc(registro.expira_em) <= agora():
        raise HTTPException(401, "Sessão inválida ou expirada. Faça login novamente.")
    usuario = session.get(Usuario, registro.usuario_id)
    if usuario is None or not usuario.ativo or usuario.senha_hash is None:
        raise HTTPException(401, "Faça login para continuar.")
    return registro, usuario, token


def resposta_sessao(registro: SessaoUsuario, usuario: Usuario, token: str) -> SessaoConsulta:
    return SessaoConsulta(usuario=UsuarioSessaoConsulta.model_validate(usuario),
                          expira_em=em_utc(registro.expira_em), csrf_token=csrf_da_sessao(token))


@dataclass(frozen=True)
class Acesso:
    usuario_id: int
    papel: PapelUsuario


def exigir_acesso(request: Request, session: Annotated[Session, Depends(obter_sessao)],
                  x_csrf_token: Annotated[str | None, Header(description="csrf_token de GET /auth/me, obrigatório nas escritas.")] = None) -> Acesso:
    # Finaliza a transação de leitura antes de o serviço abrir sua escrita.
    with session.begin():
        _, usuario, token = sessao_atual(request, session)
        acesso = Acesso(usuario.id, usuario.papel)
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        conferir_origem(request)
        if not x_csrf_token or not hmac.compare_digest(x_csrf_token.encode(), csrf_da_sessao(token).encode()):
            raise HTTPException(403, "Token CSRF inválido.")
    return acesso


def exigir_administrador(acesso: Annotated[Acesso, Depends(exigir_acesso)]) -> Acesso:
    if acesso.papel != PapelUsuario.ADMINISTRADOR:
        raise HTTPException(403, "Somente a administração pode alterar o catálogo compartilhado.")
    return acesso


@router.post("/login", response_model=SessaoConsulta,
             responses={429: RESPOSTA_LIMITE})
def login(dados: UsuarioLogin, request: Request, response: Response,
          session: Annotated[Session, Depends(obter_sessao)],
          x_bookvault_client: Annotated[str | None, Header(description="Informe book-vault.")] = None):
    conferir_origem(request)
    # Exige preflight em chamadas de outros sites; não permitir CORS aberto.
    if x_bookvault_client != "book-vault":
        raise HTTPException(403, "Informe X-BookVault-Client: book-vault.")
    with transacao_escrita(session):
        usuario = session.scalar(select(Usuario).where(Usuario.email_normalizado == str(dados.email).casefold()))
        hash_salvo = usuario.senha_hash if usuario and usuario.senha_hash else hash_ficticio()
        correta = verificar_senha(dados.senha.get_secret_value(), hash_salvo)
        if not correta or usuario is None or not usuario.ativo:
            raise HTTPException(401, "E-mail ou senha inválidos.")
        instante = agora()
        duracao = DURACAO_ESTENDIDA if dados.manter_conectado else DURACAO
        limpar_sessoes_expiradas(session, referencia=instante)
        anterior = request.cookies.get(COOKIE, "")
        if anterior:
            session.execute(delete(SessaoUsuario).where(SessaoUsuario.token_hash == resumo_token(anterior)))
        token = secrets.token_urlsafe(32)
        registro = SessaoUsuario(usuario_id=usuario.id, token_hash=resumo_token(token), expira_em=instante + duracao)
        session.add(registro)
        session.flush()
        resposta = resposta_sessao(registro, usuario, token)
    response.set_cookie(COOKIE, token, max_age=int(duracao.total_seconds()), httponly=True,
                        secure=cookie_seguro(request), samesite="lax", path="/")
    return resposta


@router.get("/me", response_model=SessaoConsulta)
def minha_conta(request: Request, session: Annotated[Session, Depends(obter_sessao)]):
    registro, usuario, token = sessao_atual(request, session)
    return resposta_sessao(registro, usuario, token)


@router.post("/logout", status_code=204, response_class=Response)
def logout(request: Request, session: Annotated[Session, Depends(obter_sessao)],
           x_csrf_token: Annotated[str | None, Header(description="csrf_token retornado pelo login ou GET /auth/me.")] = None):
    conferir_origem(request)
    with transacao_escrita(session):
        registro, _, token = sessao_atual(request, session)
        if not x_csrf_token or not hmac.compare_digest(x_csrf_token.encode(), csrf_da_sessao(token).encode()):
            raise HTTPException(403, "Token CSRF inválido.")
        session.delete(registro)
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, httponly=True, secure=cookie_seguro(request), samesite="lax", path="/")
    return response
