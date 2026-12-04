"""Operações pessoais: nunca editar o catálogo para corrigir uma biblioteca."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from cadastro import normalizar
from database import transacao_escrita
from models import Autor, BibliotecaUsuario, Genero, Livro, StatusLeitura
from schemas import AutorConsulta, LivroCadastrado, LivroConsulta


def entradas(session: Session, usuario_id: int):
    return session.scalars(select(BibliotecaUsuario).where(BibliotecaUsuario.usuario_id == usuario_id)
        .options(selectinload(BibliotecaUsuario.livro).selectinload(Livro.autores),
                 selectinload(BibliotecaUsuario.livro).selectinload(Livro.generos))
        .order_by(BibliotecaUsuario.livro_id)).all()


def obter_entrada(session: Session, usuario_id: int, livro_id: int) -> BibliotecaUsuario:
    entrada = session.scalar(select(BibliotecaUsuario).where(
        BibliotecaUsuario.usuario_id == usuario_id, BibliotecaUsuario.livro_id == livro_id))
    if entrada is None:
        # A mesma resposta para ID inexistente ou presente somente em outra conta.
        raise HTTPException(404, "Livro não encontrado na sua biblioteca.")
    return entrada


def representar(session: Session, entrada: BibliotecaUsuario) -> LivroConsulta:
    livro = entrada.livro
    particular = entrada.personalizacoes
    generos = livro.generos
    if "genero_ids" in particular:
        generos = session.scalars(select(Genero).where(Genero.id.in_(particular["genero_ids"])).order_by(Genero.id)).all()
    return LivroConsulta(id=livro.id, titulo=particular.get("titulo", livro.titulo),
        capa_url=particular.get("capa_url", livro.capa_url), status=entrada.status, avaliacao=entrada.avaliacao,
        autores=particular.get("autores", [{"id": a.id, "nome": a.nome} for a in livro.autores]),
        generos=[{"id": g.id, "nome": g.nome} for g in generos])


def resolver_generos(session: Session, ids):
    generos = session.scalars(select(Genero).where(Genero.id.in_(set(ids))).order_by(Genero.id)).all()
    inexistentes = set(ids) - {g.id for g in generos}
    if inexistentes:
        raise HTTPException(422, {"mensagem": "Escolha gêneros existentes no catálogo de GET /generos.",
                                  "genero_ids_inexistentes": sorted(inexistentes)})
    return generos


def identidade(livro: LivroConsulta):
    return normalizar(livro.titulo), frozenset(normalizar(a.nome) for a in livro.autores)


def avaliar_na_biblioteca(livro_id, dados, session: Session, usuario_id: int) -> LivroConsulta:
    with transacao_escrita(session):
        entrada = obter_entrada(session, usuario_id, livro_id)
        if dados.avaliacao is not None and entrada.status not in {StatusLeitura.LIDO, StatusLeitura.RELENDO}:
            raise HTTPException(409, "Só é possível adicionar ou alterar a avaliação de livros com status Lido ou Relendo.")
        # null pode remover a nota em qualquer status. Alterar status não remove notas.
        entrada.avaliacao = dados.avaliacao
        session.flush()
        resposta = representar(session, entrada)
    return resposta


def conflito(livro: LivroConsulta, status=None, edicao=False):
    mensagem = "A alteração resultaria em um livro já cadastrado." if edicao else (
        "Este livro já está cadastrado e já possui esse mesmo status." if livro.status == status
        else "Este livro já está cadastrado. Deseja alterar o status?")
    raise HTTPException(409, {"mensagem": mensagem, "livro": livro.model_dump(mode="json")})


def cadastrar_na_biblioteca(dados, session: Session, usuario_id: int) -> LivroCadastrado:
    with transacao_escrita(session):
        generos = resolver_generos(session, dados.genero_ids)
        nomes = {}
        for nome in dados.autores or ["Autor desconhecido"]:
            nomes.setdefault(normalizar(nome), nome)
        chave = normalizar(dados.titulo), frozenset(nomes)
        for entrada in entradas(session, usuario_id):
            atual = representar(session, entrada)
            if identidade(atual) == chave:
                conflito(atual, dados.status)
        livro = None
        candidatos = session.scalars(select(Livro).where(Livro.titulo_normalizado == chave[0])
                                    .options(selectinload(Livro.autores))).all()
        for candidato in candidatos:
            if {a.nome_normalizado for a in candidato.autores} == set(nomes):
                livro = candidato
                break
        existentes = session.scalars(select(Autor).where(Autor.nome_normalizado.in_(nomes))).all()
        if livro is not None:
            ja_tem = session.scalar(select(BibliotecaUsuario).where(
                BibliotecaUsuario.usuario_id == usuario_id, BibliotecaUsuario.livro_id == livro.id))
            if ja_tem is not None:
                conflito(representar(session, ja_tem), dados.status)
        else:
            por_nome = {a.nome_normalizado: a for a in existentes}
            autores = []
            for chave_autor, nome in nomes.items():
                autor = por_nome.get(chave_autor)
                if autor is None:
                    autor = Autor(nome=nome, nome_normalizado=chave_autor)
                    session.add(autor)
                autores.append(autor)
            livro = Livro(titulo=dados.titulo, titulo_normalizado=normalizar(dados.titulo),
                          capa_url=dados.capa_url, status=dados.status, autores=autores, generos=generos)
            session.add(livro)
            session.flush()
        particular = {}
        if dados.titulo != livro.titulo:
            particular["titulo"] = dados.titulo
        if "capa_url" in dados.model_fields_set and dados.capa_url != livro.capa_url:
            particular["capa_url"] = dados.capa_url
        if {g.id for g in generos} != {g.id for g in livro.generos}:
            particular["genero_ids"] = [g.id for g in generos]
        entrada = BibliotecaUsuario(usuario_id=usuario_id, livro_id=livro.id, status=dados.status,
                                    personalizacoes=particular)
        session.add(entrada)
        session.flush()
        resposta = LivroCadastrado(mensagem="Livro cadastrado com sucesso", livro=representar(session, entrada),
                                   autores_reutilizados=[AutorConsulta.model_validate(a) for a in existentes])
    return resposta


def editar_na_biblioteca(livro_id, dados, session: Session, usuario_id: int) -> LivroConsulta:
    with transacao_escrita(session):
        entrada = obter_entrada(session, usuario_id, livro_id)
        particular = dict(entrada.personalizacoes)
        campos = dados.model_fields_set
        if "titulo" in campos:
            particular["titulo"] = dados.titulo
        if "capa_url" in campos:
            particular["capa_url"] = dados.capa_url
        if "genero_ids" in campos:
            particular["genero_ids"] = [g.id for g in resolver_generos(session, dados.genero_ids)]
        if dados.autores:
            nomes = {}
            for nome in dados.autores:
                nomes.setdefault(normalizar(nome), nome)
            existentes = session.scalars(select(Autor).where(Autor.nome_normalizado.in_(nomes))).all()
            por_nome = {a.nome_normalizado: a.id for a in existentes}
            particular["autores"] = [{"id": por_nome.get(chave), "nome": nome} for chave, nome in nomes.items()]
        entrada.personalizacoes = particular
        novo = representar(session, entrada)
        for outra in entradas(session, usuario_id):
            if outra.livro_id != livro_id:
                atual = representar(session, outra)
                if identidade(atual) == identidade(novo):
                    conflito(atual, edicao=True)
        session.flush()
    return novo


def listar_biblioteca(session, usuario_id, autor_id=None, autor_nome=None, titulo=None):
    if autor_id is not None and autor_nome is not None:
        raise HTTPException(422, "Escolha apenas um filtro: autor_id ou autor_nome.")
    for valor in (autor_nome, titulo):
        if valor is not None and not normalizar(valor):
            raise HTTPException(422, "Informe parte do nome/título ou omita o filtro.")
    # O banco seleciona somente os vínculos da conta. Filtrar os valores efetivos
    # em Python permite pesquisar também as personalizações sem expor o catálogo.
    livros = [representar(session, e) for e in entradas(session, usuario_id)]
    if autor_id is not None:
        livros = [l for l in livros if any(a.id == autor_id for a in l.autores)]
    if autor_nome is not None:
        livros = [l for l in livros if any(normalizar(autor_nome) in normalizar(a.nome) for a in l.autores)]
    if titulo is not None:
        livros = [l for l in livros if normalizar(titulo) in normalizar(l.titulo)]
    mensagem = "Biblioteca consultada com sucesso" if livros else (
        "Nenhum livro encontrado para os filtros informados" if titulo is not None else
        "Nenhum livro encontrado para esse autor" if autor_id is not None or autor_nome is not None else
        "Sua biblioteca está vazia")
    return {"mensagem": mensagem, "livros": livros}
