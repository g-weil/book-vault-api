from sqlalchemy.orm import Session

from biblioteca import editar_na_biblioteca
from schemas import LivroConsulta, LivroEdicao


def editar_livro(livro_id: int, dados: LivroEdicao, session: Session, usuario_id: int) -> LivroConsulta:
    return editar_na_biblioteca(livro_id, dados, session, usuario_id)
