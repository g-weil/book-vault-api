"""Preparação única da biblioteca legada; não ativa contas nem implementa login."""
import os

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from database import bloquear_escrita, engine
from models import BibliotecaUsuario, Livro, PapelUsuario, Usuario


def preparar_proprietario(conexao, nome: str, email: str) -> dict:
    nome = " ".join(nome.split())
    email = email.strip()
    if not nome or len(nome) > 120 or len(email) > 320 or "@" not in email:
        raise ValueError("Informe nome e e-mail válidos para a conta local.")
    with Session(conexao) as session, session.begin():
        bloquear_escrita(session.connection())
        # Criar somente as tabelas aditivas, sem alterar ou remover as legadas.
        Usuario.__table__.create(session.connection(), checkfirst=True)
        BibliotecaUsuario.__table__.create(session.connection(), checkfirst=True)
        usuarios = session.scalars(select(Usuario)).all()
        if usuarios:
            if len(usuarios) != 1 or usuarios[0].email_normalizado != email.casefold() or usuarios[0].papel != PapelUsuario.ADMINISTRADOR:
                raise ValueError("Já existem contas. Não atribuir a biblioteca automaticamente.")
            # Uma repetição nunca recopia status nem adota cadastros posteriores.
            quantidade = session.scalar(select(func.count()).select_from(BibliotecaUsuario).where(
                BibliotecaUsuario.usuario_id == usuarios[0].id))
            return {"criada": False, "livros_vinculados": quantidade}
        usuario = Usuario(nome=nome, email=email, email_normalizado=email.casefold(),
                          papel=PapelUsuario.ADMINISTRADOR, ativo=False, senha_hash=None)
        session.add(usuario)
        session.flush()
        livros = session.scalars(select(Livro).order_by(Livro.id)).all()
        for livro in livros:
            session.add(BibliotecaUsuario(usuario_id=usuario.id, livro_id=livro.id,
                                         status=livro.status, personalizacoes={}))
        session.flush()
        return {"criada": True, "livros_vinculados": len(livros)}


if __name__ == "__main__":
    resultado = preparar_proprietario(engine, os.environ.get("BOOK_VAULT_ADMIN_NAME", ""),
                                     os.environ.get("BOOK_VAULT_ADMIN_EMAIL", ""))
    print(resultado)
