from sqlalchemy.orm import Session

from schemas import LivroCadastro, LivroCadastrado


def normalizar(texto: str) -> str:
    return " ".join(texto.split()).casefold()


def cadastrar_livro(dados: LivroCadastro, session: Session, usuario_id: int) -> LivroCadastrado:
    from biblioteca import cadastrar_na_biblioteca
    return cadastrar_na_biblioteca(dados, session, usuario_id)
