import unittest
from unittest.mock import patch

from sqlalchemy import select
from sqlalchemy.orm import Session

import ativar_usuario
from database import Base, criar_engine
from models import BibliotecaUsuario, Livro, PapelUsuario, StatusLeitura, Usuario
from senhas import gerar_hash, validar_senha, verificar_senha


class TestSenhas(unittest.TestCase):
    def test_hash_aleatorio_e_verificacao_sem_normalizar(self):
        senha = " Uma frase de teste longa! "
        primeiro, segundo = gerar_hash(senha), gerar_hash(senha)
        self.assertNotEqual(primeiro, segundo)
        self.assertTrue(primeiro.startswith("$argon2id$"))
        self.assertNotIn(senha, primeiro)
        self.assertTrue(verificar_senha(senha, primeiro))
        self.assertFalse(verificar_senha("Senha incorreta de teste!", primeiro))
        self.assertFalse(verificar_senha(senha.strip(), primeiro))

    def test_limites_e_hash_invalido(self):
        for senha in ("", "a" * 6, " " * 7, "a" * 129):
            with self.subTest(tamanho=len(senha)), self.assertRaises(ValueError):
                validar_senha(senha)
        validar_senha("a" * 7)
        validar_senha("a" * 128)
        self.assertFalse(verificar_senha("senha", None))
        self.assertFalse(verificar_senha("senha", "hash inválido"))


class TestAtivacao(unittest.TestCase):
    def setUp(self):
        self.engine = criar_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.addCleanup(self.engine.dispose)
        with Session(self.engine) as session, session.begin():
            session.add_all([
                Usuario(id=1, nome="Admin teste", email="admin@example.com", email_normalizado="admin@example.com", papel=PapelUsuario.ADMINISTRADOR),
                Usuario(id=2, nome="Comum", email="comum@example.com", email_normalizado="comum@example.com"),
                Livro(id=1, titulo="Preservado", titulo_normalizado="preservado", status=StatusLeitura.LIDO),
            ])
            session.flush()
            session.add(BibliotecaUsuario(usuario_id=1, livro_id=1, status=StatusLeitura.LIDO))

    def test_ativa_conta_preservando_biblioteca_e_impede_redefinicao(self):
        senha = "Frase longa apenas para teste!"
        ativar_usuario.ativar_administrador(self.engine, " ADMIN@example.com ", senha)
        with Session(self.engine) as session:
            usuario = session.get(Usuario, 1)
            hash_original = usuario.senha_hash
            self.assertTrue(usuario.ativo)
            self.assertTrue(verificar_senha(senha, hash_original))
            self.assertEqual(usuario.papel, PapelUsuario.ADMINISTRADOR)
            self.assertEqual(session.get(Livro, 1).titulo, "Preservado")
            self.assertEqual(session.scalar(select(BibliotecaUsuario)).status, StatusLeitura.LIDO)
        with self.assertRaises(ValueError):
            ativar_usuario.ativar_administrador(self.engine, "admin@example.com", "Outra frase longa de teste!")
        with Session(self.engine) as session:
            self.assertEqual(session.get(Usuario, 1).senha_hash, hash_original)

    def test_conta_ausente_comum_ou_senha_invalida_nao_ativa(self):
        for email, senha in (("ausente@example.com", "Frase longa apenas para teste!"),
                             ("comum@example.com", "Frase longa apenas para teste!"),
                             ("admin@example.com", "curta")):
            with self.subTest(email=email), self.assertRaises(ValueError):
                ativar_usuario.ativar_administrador(self.engine, email, senha)
        with Session(self.engine) as session:
            for usuario in session.scalars(select(Usuario)):
                self.assertFalse(usuario.ativo)
                self.assertIsNone(usuario.senha_hash)

    def test_confirmacao_divergente_nao_chama_ativacao(self):
        with patch.object(ativar_usuario, "engine") as engine, \
             patch("sys.stdin.isatty", return_value=True), \
             patch("builtins.input", return_value="admin@example.com"), \
             patch("getpass.getpass", side_effect=["Frase longa apenas para teste!", "diferente"]), \
             patch.object(ativar_usuario, "ativar_administrador") as ativar:
            engine.dialect.name = "postgresql"
            self.assertEqual(ativar_usuario.main(), 1)
            ativar.assert_not_called()

    def test_terminal_nao_interativo_nao_pede_senha(self):
        with patch.object(ativar_usuario, "engine") as engine, \
             patch("sys.stdin.isatty", return_value=False), patch("getpass.getpass") as pedir:
            engine.dialect.name = "postgresql"
            self.assertEqual(ativar_usuario.main(), 1)
            pedir.assert_not_called()
