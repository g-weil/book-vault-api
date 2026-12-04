from contextlib import asynccontextmanager
from pathlib import Path as Caminho
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import Session

import models  # Registra as tabelas em Base.metadata antes de criá-las.
from catalogo import carregar_generos
from cadastro import cadastrar_livro, normalizar
from autores import cadastrar_autor, editar_autor, excluir_autor
from database import SessionLocal, obter_sessao, preparar_banco, transacao_escrita
from usuarios import cadastrar_usuario
from edicao import editar_livro
from autenticacao import Acesso, exigir_acesso, exigir_administrador, router as autenticacao_router
from biblioteca import avaliar_na_biblioteca, listar_biblioteca, obter_entrada, representar
from limites import LimitadorTentativas, RESPOSTA_LIMITE
from limpar_sessoes import limpar_sessoes_expiradas
from schemas import (
    AutorCadastro,
    AutorEdicao,
    AutorConsulta,
    BibliotecaConsulta,
    GeneroConsulta,
    LivroCadastro,
    LivroCadastrado,
    LivroConsulta,
    LivroStatusAlteracao,
    LivroEdicao,
    LivroAvaliacaoAlteracao,
    UsuarioCadastro,
    UsuarioConsulta,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    preparar_banco()
    with SessionLocal() as session, transacao_escrita(session):
        carregar_generos(session)
        limpar_sessoes_expiradas(session)
    yield


app = FastAPI(title="Book Vault API", lifespan=lifespan)
app.include_router(autenticacao_router)
limitador_tentativas = LimitadorTentativas()


@app.exception_handler(RequestValidationError)
async def erros_de_entrada(request, erro):
    if request.url.path in {"/usuarios", "/auth/login", "/auth/logout"} and request.method == "POST":
        # Erros de validação não devem devolver a senha ou o corpo enviado.
        detalhes = [{chave: item[chave] for chave in ("loc", "msg", "type")} for item in erro.errors()]
        return JSONResponse(status_code=422, content={"detail": detalhes})
    return await request_validation_exception_handler(request, erro)


@app.post("/usuarios", response_model=UsuarioConsulta, status_code=201, tags=["Usuários"],
          responses={409: {"description": "E-mail já cadastrado."}, 422: {"description": "Dados inválidos."},
                     429: RESPOSTA_LIMITE})
def criar_usuario(dados: UsuarioCadastro, session: Annotated[Session, Depends(obter_sessao)]):
    return cadastrar_usuario(dados, session)

FRONTEND = Caminho(__file__).resolve().parent / "frontend"
app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


@app.middleware("http")
async def revalidar_frontend(request, call_next):
    if request.method == "POST":
        # Usar o endereço interpretado pelo servidor, nunca ler X-Forwarded-For
        # diretamente. O Uvicorn deve confiar somente no proxy configurado.
        endereco = request.client.host if request.client else "sem-cliente"
        espera = limitador_tentativas.registrar(request.url.path, endereco)
        if espera is not None:
            return JSONResponse(
                status_code=429,
                content={"detail": f"Muitas tentativas. Aguarde {espera} segundos e tente novamente."},
                headers={"Retry-After": str(espera), "Cache-Control": "no-store"},
            )
    resposta = await call_next(request)
    if request.url.path.startswith(("/auth/", "/livros", "/autores")) or request.url.path == "/usuarios":
        resposta.headers["Cache-Control"] = "no-store"
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        # Revalida os arquivos a cada acesso durante o desenvolvimento local.
        resposta.headers["Cache-Control"] = "no-cache"
    return resposta


@app.get("/", include_in_schema=False)
def pagina_biblioteca():
    return FileResponse(FRONTEND / "index.html")


@app.get("/health", include_in_schema=False)
def saude(session: Annotated[Session, Depends(obter_sessao)]):
    session.execute(select(1))
    return {"status": "ok"}


@app.post(
    "/livros",
    response_model=LivroCadastrado,
    status_code=201,
    tags=["Livros"],
    responses={
        409: {"description": "Livro já cadastrado; retorna os dados existentes sem alterar o status."},
        422: {"description": "Dados inválidos ou IDs de gêneros inexistentes."},
    },
)
def criar_livro(dados: LivroCadastro, session: Annotated[Session, Depends(obter_sessao)],
                acesso: Annotated[Acesso, Depends(exigir_acesso)]):
    return cadastrar_livro(dados, session, acesso.usuario_id)


@app.delete(
    "/livros/{livro_id}", status_code=204, response_class=Response, tags=["Livros"],
    responses={404: {"description": "Livro não encontrado."}},
)
def remover_livro(
    livro_id: Annotated[int, Path(gt=0)],
    session: Annotated[Session, Depends(obter_sessao)],
    acesso: Annotated[Acesso, Depends(exigir_acesso)],
):
    with transacao_escrita(session):
        entrada = obter_entrada(session, acesso.usuario_id, livro_id)
        session.delete(entrada)
    return Response(status_code=204)


@app.patch(
    "/livros/{livro_id}",
    response_model=LivroConsulta,
    tags=["Livros"],
    responses={
        404: {"description": "Livro não encontrado."},
        409: {"description": "A edição resultaria em um livro duplicado."},
        422: {"description": "Dados inválidos ou gêneros inexistentes."},
    },
)
def atualizar_livro(
    livro_id: Annotated[int, Path(gt=0)],
    dados: LivroEdicao,
    session: Annotated[Session, Depends(obter_sessao)],
    acesso: Annotated[Acesso, Depends(exigir_acesso)],
):
    return editar_livro(livro_id, dados, session, acesso.usuario_id)


@app.patch(
    "/livros/{livro_id}/status",
    response_model=LivroConsulta,
    tags=["Livros"],
    responses={404: {"description": "Livro não encontrado."}},
)
def alterar_status(
    livro_id: Annotated[int, Path(gt=0)],
    dados: LivroStatusAlteracao,
    session: Annotated[Session, Depends(obter_sessao)],
    acesso: Annotated[Acesso, Depends(exigir_acesso)],
):
    with transacao_escrita(session):
        entrada = obter_entrada(session, acesso.usuario_id, livro_id)
        entrada.status = dados.status
        resposta = representar(session, entrada)
    return resposta


@app.patch("/livros/{livro_id}/avaliacao", response_model=LivroConsulta, tags=["Livros"],
           responses={404: {"description": "Livro ausente da própria biblioteca."},
                      409: {"description": "Status não permite adicionar/alterar avaliação."},
                      422: {"description": "Nota inválida ou dados incorretos."}})
def alterar_avaliacao(livro_id: Annotated[int, Path(gt=0)], dados: LivroAvaliacaoAlteracao,
                     session: Annotated[Session, Depends(obter_sessao)],
                     acesso: Annotated[Acesso, Depends(exigir_acesso)]):
    return avaliar_na_biblioteca(livro_id, dados, session, acesso.usuario_id)


@app.post(
    "/autores", response_model=AutorConsulta, status_code=201, tags=["Autores"],
    responses={409: {"description": "Autor já cadastrado."}},
)
def criar_autor(dados: AutorCadastro, session: Annotated[Session, Depends(obter_sessao)],
               acesso: Annotated[Acesso, Depends(exigir_acesso)]):
    return cadastrar_autor(dados, session)


@app.patch(
    "/autores/{autor_id}", response_model=AutorConsulta, tags=["Autores"],
    responses={404: {"description": "Autor não encontrado."}, 409: {"description": "Nome já utilizado."}},
)
def atualizar_autor(
    autor_id: Annotated[int, Path(gt=0)],
    dados: AutorEdicao,
    session: Annotated[Session, Depends(obter_sessao)],
    acesso: Annotated[Acesso, Depends(exigir_administrador)],
):
    return editar_autor(autor_id, dados, session)


@app.delete(
    "/autores/{autor_id}", status_code=204, response_class=Response, tags=["Autores"],
    responses={
        404: {"description": "Autor não encontrado."},
        409: {"description": "Autor possui livros vinculados."},
    },
)
def remover_autor(
    autor_id: Annotated[int, Path(gt=0)],
    session: Annotated[Session, Depends(obter_sessao)],
    acesso: Annotated[Acesso, Depends(exigir_administrador)],
):
    excluir_autor(autor_id, session)
    return Response(status_code=204)


@app.get("/autores", response_model=list[AutorConsulta], tags=["Autores"])
def listar_autores(
    session: Annotated[Session, Depends(obter_sessao)],
    acesso: Annotated[Acesso, Depends(exigir_acesso)],
    nome: Annotated[
        str | None,
        Query(min_length=1, description="Parte do nome do autor; omita para listar todos."),
    ] = None,
):
    consulta = select(models.Autor).order_by(models.Autor.id)
    if nome is not None:
        termo = normalizar(nome)
        if not termo:
            raise HTTPException(status_code=422, detail="Informe parte do nome ou omita o filtro.")
        consulta = consulta.where(models.Autor.nome_normalizado.contains(termo, autoescape=True))
    return session.scalars(consulta).all()


@app.get("/generos", response_model=list[GeneroConsulta], tags=["Gêneros"])
def listar_generos(session: Annotated[Session, Depends(obter_sessao)],
                   acesso: Annotated[Acesso, Depends(exigir_acesso)]):
    consulta = select(models.Genero).order_by(models.Genero.id)
    return session.scalars(consulta).all()


@app.get("/livros", response_model=BibliotecaConsulta, tags=["Livros"])
def listar_livros(
    session: Annotated[Session, Depends(obter_sessao)],
    acesso: Annotated[Acesso, Depends(exigir_acesso)],
    autor_id: Annotated[int | None, Query(gt=0, description="ID do autor; use apenas um filtro.")] = None,
    autor_nome: Annotated[
        str | None, Query(min_length=1, description="Parte do nome do autor; use apenas um filtro.")
    ] = None,
    titulo: Annotated[str | None, Query(min_length=1, description="Parte do título; pode combinar com autor.")] = None,
):
    return listar_biblioteca(session, acesso.usuario_id, autor_id, autor_nome, titulo)
