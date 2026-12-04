import unittest

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from database import Base, criar_engine
from models import BibliotecaUsuario, Livro, StatusLeitura, Usuario
from preparar_usuarios import preparar_proprietario


class TestPreparacaoUsuarios(unittest.TestCase):
    def setUp(self):
        self.engine = criar_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.addCleanup(self.engine.dispose)
        with Session(self.engine) as session, session.begin():
            session.add(Livro(id=12, titulo="Original", titulo_normalizado="original", status=StatusLeitura.LIDO))

    def test_prepara_banco_legado_e_repeticao_preserva_status_pessoal(self):
        with self.engine.begin() as conn:
            BibliotecaUsuario.__table__.drop(conn)
            Usuario.__table__.drop(conn)
        self.assertEqual(preparar_proprietario(self.engine, "Pessoa", "A@example.com"),
                         {"criada": True, "livros_vinculados": 1})
        with Session(self.engine) as session, session.begin():
            usuario = session.scalar(select(Usuario))
            self.assertFalse(usuario.ativo)
            self.assertIsNone(usuario.senha_hash)
            self.assertEqual(usuario.email_normalizado, "a@example.com")
            entrada = session.scalar(select(BibliotecaUsuario))
            self.assertEqual(entrada.livro_id, 12)
            self.assertEqual(entrada.status, StatusLeitura.LIDO)
            entrada.status = StatusLeitura.RELENDO
        self.assertFalse(preparar_proprietario(self.engine, "Pessoa", "a@example.com")["criada"])
        with Session(self.engine) as session:
            self.assertEqual(session.scalar(select(BibliotecaUsuario)).status, StatusLeitura.RELENDO)
            self.assertEqual(session.get(Livro, 12).titulo, "Original")
            self.assertEqual(session.get(Livro, 12).status, StatusLeitura.LIDO)

    def test_recusa_outro_proprietario_sem_mudar_dados(self):
        preparar_proprietario(self.engine, "Pessoa", "a@example.com")
        with self.assertRaises(ValueError):
            preparar_proprietario(self.engine, "Outra", "b@example.com")
        with Session(self.engine) as session:
            self.assertEqual(len(session.scalars(select(Usuario)).all()), 1)

    def test_dados_invalidos_nao_criam_tabelas(self):
        with self.engine.begin() as conn:
            BibliotecaUsuario.__table__.drop(conn)
            Usuario.__table__.drop(conn)
        with self.assertRaises(ValueError):
            preparar_proprietario(self.engine, "", "email")
        self.assertNotIn("usuarios", inspect(self.engine).get_table_names())
