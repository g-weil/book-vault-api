"""Manutenção de registros já expirados; não renova nem revoga sessões válidas."""
from datetime import datetime, timezone
import json
import sys

from sqlalchemy import delete
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from database import engine, transacao_escrita
from models import SessaoUsuario


def limpar_sessoes_expiradas(session: Session, referencia: datetime | None = None) -> int:
    """O chamador controla a transação; usar UTC e a condição expira_em <= corte."""
    corte = referencia if referencia is not None else datetime.now(timezone.utc)
    if corte.tzinfo is None or corte.utcoffset() is None:
        raise ValueError("A referência da limpeza precisa ter fuso horário explícito.")
    resultado = session.execute(
        delete(SessaoUsuario).where(SessaoUsuario.expira_em <= corte.astimezone(timezone.utc)),
        execution_options={"synchronize_session": False},
    )
    return resultado.rowcount


def main() -> int:
    if engine.dialect.name != "postgresql":
        print("Use o contêiner da aplicação conectado ao PostgreSQL: python limpar_sessoes.py", file=sys.stderr)
        return 1
    try:
        with Session(engine) as session, transacao_escrita(session):
            quantidade = limpar_sessoes_expiradas(session)
    except SQLAlchemyError:
        print("Não foi possível concluir a limpeza. A transação foi desfeita; confira o banco.", file=sys.stderr)
        return 1
    print(json.dumps({"sessoes_expiradas_removidas": quantidade}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
