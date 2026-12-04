"""Fluxos HTTP em um banco PostgreSQL descartável criado pela própria suíte."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session, sessionmaker

import database
import main
import test_menu
from cliente_api import ErroAPI
from models import Autor, BibliotecaUsuario, PapelUsuario, Usuario
from models import Genero, Livro, StatusLeitura
import migracao
from ativar_usuario import ativar_administrador
from preparar_usuarios import preparar_proprietario
from senhas import verificar_senha


@unittest.skipUnless(
    os.environ.get("BOOK_VAULT_TEST_DATABASE_URL"),
    "Defina BOOK_VAULT_TEST_DATABASE_URL para testar PostgreSQL em banco descartável.",
)
class TestPostgreSQL(test_menu.TestMenu):
    def test_comando_manual_limpa_expiradas_no_banco_temporario(self):
        import json
        import subprocess
        import sys
        from datetime import datetime, timedelta, timezone
        from models import SessaoUsuario
        self.api.requisitar("GET", "/generos")
        conta_antes = self.api.requisitar("GET", "/auth/me")
        with Session(self.engine) as session, session.begin():
            dono = session.scalar(select(Usuario))
            session.add(SessaoUsuario(usuario_id=dono.id, token_hash="a" * 64,
                                     expira_em=datetime.now(timezone.utc)-timedelta(days=1)))
        ambiente = os.environ.copy()
        ambiente["DATABASE_URL"] = self.engine.url.render_as_string(hide_password=False)
        for esperado in (1, 0):
            resultado = subprocess.run([sys.executable, "limpar_sessoes.py"], env=ambiente,
                                       capture_output=True, text=True, timeout=15)
            self.assertEqual(resultado.returncode, 0, "O comando de limpeza falhou no banco descartável.")
            self.assertEqual(json.loads(resultado.stdout), {"sessoes_expiradas_removidas": esperado})
        self.assertEqual(self.api.requisitar("GET", "/auth/me"), conta_antes)

    def test_cadastros_concorrentes_mesmo_email_nao_duplicam(self):
        corpo = {"nome": "Pessoa", "email": "mesma@example.com", "senha": "teste77"}
        self.assertEqual(self.simultaneos([("POST", "/usuarios", corpo), ("POST", "/usuarios", corpo)]), [201, 409])
        with Session(self.engine) as session:
            self.assertEqual(len(session.scalars(select(Usuario)).all()), 1)

    def test_ativacao_administrativa_preserva_livros_no_postgres(self):
        # Legado anterior às contas: inserir somente no banco descartável.
        with Session(self.engine) as session, session.begin():
            session.add(Livro(id=41, titulo="Legado", titulo_normalizado="legado", status=StatusLeitura.LIDO))
        livro = {"id": 41}
        preparar_proprietario(self.engine, "Admin de teste", "admin@example.com")
        ativar_administrador(self.engine, "admin@example.com", "Frase exclusiva do teste PostgreSQL!")
        with Session(self.engine) as session:
            usuario = session.scalar(select(Usuario))
            self.assertTrue(usuario.ativo)
            self.assertTrue(verificar_senha("Frase exclusiva do teste PostgreSQL!", usuario.senha_hash))
            self.assertEqual(session.scalar(select(BibliotecaUsuario)).livro_id, livro["id"])
        self.api.requisitar("POST", "/auth/login", {"email": "admin@example.com", "senha": "Frase exclusiva do teste PostgreSQL!"})
        self.assertEqual(self.api.requisitar("GET", "/livros")["livros"][0]["id"], livro["id"])

    @classmethod
    def criar_banco_teste(cls):
        # A URL permite criar um novo banco; não apagamos tabelas do banco informado.
        cls.admin = database.criar_engine(os.environ["BOOK_VAULT_TEST_DATABASE_URL"])
        if cls.admin.dialect.name != "postgresql":
            cls.admin.dispose()
            raise ValueError("Os testes PostgreSQL exigem uma URL PostgreSQL.")
        cls.nome_temporario = "book_vault_test_" + uuid4().hex
        with cls.admin.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.exec_driver_sql(f'CREATE DATABASE "{cls.nome_temporario}"')
        cls.addClassCleanup(cls.remover_banco_teste)
        return database.criar_engine(cls.admin.url.set(database=cls.nome_temporario))

    @classmethod
    def remover_banco_teste(cls):
        # Exclusivamente o nome aleatório criado acima, nunca o banco da URL.
        if hasattr(cls, "engine"):
            cls.engine.dispose()
        try:
            with cls.admin.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                conn.exec_driver_sql(f'DROP DATABASE "{cls.nome_temporario}"')
        finally:
            cls.admin.dispose()

    def test_inicializacao_repetida_preserva_dados_e_catalogo(self):
        livro = self.cadastrar()

        async def iniciar():
            async with main.lifespan(main.app):
                pass

        with patch.object(database, "engine", self.engine), patch.object(
            main, "SessionLocal", sessionmaker(bind=self.engine)
        ):
            for _ in range(2):
                asyncio.run(iniciar())
        self.assertEqual(len(inspect(self.engine).get_table_names()), 8)
        self.assertEqual(len(self.api.requisitar("GET", "/generos")), 19)
        self.assertEqual(self.api.requisitar("GET", "/livros")["livros"][0]["id"], livro["id"])

    def simultaneos(self, pedidos):
        if any(caminho.startswith(("/livros", "/autores")) for _, caminho, _ in pedidos):
            self.api.requisitar("GET", "/generos")
        barreira = threading.Barrier(len(pedidos))

        def enviar(pedido):
            barreira.wait(timeout=5)
            metodo, caminho, corpo = pedido
            try:
                self.api.requisitar(metodo, caminho, corpo)
                return 201 if metodo == "POST" else 200
            except ErroAPI as erro:
                return erro.codigo

        with ThreadPoolExecutor(max_workers=len(pedidos)) as executor:
            return sorted(executor.map(enviar, pedidos))

    def test_cadastros_simultaneos_nao_duplicam_livros_ou_autores(self):
        corpo = {
            "titulo": "Livro simultâneo", "autores": ["Autor simultâneo"],
            "genero_ids": [1], "status": "Lido",
        }
        self.assertEqual(self.simultaneos([("POST", "/livros", corpo)] * 2), [201, 409])
        self.assertEqual(len(self.api.requisitar("GET", "/livros")["livros"]), 1)
        self.assertEqual(len(self.api.requisitar("GET", "/autores")), 1)
        pedidos = [("POST", "/autores", {"nome": "Outro autor"})] * 2
        self.assertEqual(self.simultaneos(pedidos), [201, 409])

    def test_edicoes_simultaneas_rejeitam_conflito(self):
        primeiro = self.cadastrar("Primeiro")
        segundo = self.cadastrar("Segundo")
        pedidos = [
            ("PATCH", f"/livros/{livro['id']}", {
                "titulo": "Mesmo destino", "autores": ["Autor novo"],
            }) for livro in [primeiro, segundo]
        ]
        self.assertEqual(self.simultaneos(pedidos), [200, 409])
        livros = self.api.requisitar("GET", "/livros")["livros"]
        self.assertEqual(sum(livro["titulo"] == "Mesmo destino" for livro in livros), 1)
        # Autor particular não é publicado no catálogo.
        self.assertEqual(len(self.api.requisitar("GET", "/autores")), 1)

    def test_rollback_libera_bloqueio_e_nao_grava_autor(self):
        with Session(self.engine) as session:
            with self.assertRaisesRegex(ValueError, "falha simulada"):
                with database.transacao_escrita(session):
                    session.add(Autor(nome="Não salvar", nome_normalizado="não salvar"))
                    session.flush()
                    raise ValueError("falha simulada")
        self.assertEqual(self.api.requisitar("GET", "/autores"), [])
        self.cadastrar()
        with self.engine.connect() as connection:
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM livros")), 1)

    def test_estrutura_usuarios_status_e_personalizacoes_no_postgresql(self):
        livro = self.cadastrar()
        with Session(self.engine) as session, session.begin():
            primeiro = Usuario(nome="Pessoa A", email="a@example.com", email_normalizado="a@example.com")
            segundo = Usuario(nome="Pessoa B", email="b@example.com", email_normalizado="b@example.com")
            session.add_all([primeiro, segundo])
            session.flush()
            ids_pessoais = [primeiro.id, segundo.id]
            self.assertEqual(primeiro.papel, PapelUsuario.USUARIO)
            self.assertFalse(primeiro.ativo)
            session.add_all([
                BibliotecaUsuario(usuario_id=primeiro.id, livro_id=livro["id"], status=StatusLeitura.LIDO,
                                  personalizacoes={"titulo": "Título particular", "capa_url": None}),
                BibliotecaUsuario(usuario_id=segundo.id, livro_id=livro["id"], status=StatusLeitura.LENDO),
            ])
        with Session(self.engine) as session, session.begin():
            entradas = session.query(BibliotecaUsuario).filter(BibliotecaUsuario.usuario_id.in_(ids_pessoais)).order_by(BibliotecaUsuario.usuario_id).all()
            self.assertEqual(entradas[0].personalizacoes["titulo"], "Título particular")
            self.assertEqual(entradas[1].personalizacoes, {})
            session.delete(entradas[0])
        self.assertEqual(len(self.api.requisitar("GET", "/livros")["livros"]), 1)
        with self.engine.connect() as connection:
            self.assertEqual(connection.scalar(text("SELECT count(*) FROM biblioteca_usuario")), 2)

    def criar_origem_sqlite(self, caminho):
        origem = database.criar_engine(f"sqlite:///{caminho.as_posix()}")
        try:
            database.Base.metadata.create_all(origem)
            with Session(origem) as session, session.begin():
                autores = [
                    Autor(id=11, nome="Autora Á", nome_normalizado="autora á"),
                    Autor(id=12, nome="Autor B", nome_normalizado="autor b"),
                ]
                session.add(Autor(id=21, nome="Sem vínculo", nome_normalizado="sem vínculo"))
                session.add(Livro(
                    id=37, titulo="Livro com dois autores", titulo_normalizado="livro com dois autores",
                    status=StatusLeitura.RELENDO, capa_url="https://example.com/capa.jpg",
                    autores=autores,
                    generos=[Genero(id=9, nome="Fantasia"), Genero(id=10, nome="Terror")],
                ))
        finally:
            origem.dispose()

    def test_migracao_preserva_ids_vinculos_backup_e_proximos_ids(self):
        database.Base.metadata.drop_all(self.engine)  # Apenas o banco descartável da suíte.
        with tempfile.TemporaryDirectory(prefix="book-vault-copy-test-") as diretorio:
            origem = Path(diretorio) / "origem.db"
            self.criar_origem_sqlite(origem)
            resultado = migracao.migrar_sqlite(origem, self.engine, Path(diretorio) / "backups")
            self.assertTrue(Path(resultado["backup"]).is_file())
            self.assertEqual(resultado["registros"], {
                "autores": 3, "generos": 2, "livros": 1,
                "livros_autores": 2, "livros_generos": 2,
            })
            with closing(sqlite3.connect(origem)) as connection:
                self.assertEqual(connection.execute("SELECT id FROM livros").fetchone()[0], 37)
            with self.engine.connect() as connection:
                migracao.conferir_registros(connection, migracao.ler_registros(Path(resultado["backup"])))
            with Session(self.engine) as session, session.begin():
                autor = Autor(nome="Próximo", nome_normalizado="próximo")
                genero = Genero(nome="Próximo gênero")
                livro = Livro(titulo="Próximo", titulo_normalizado="próximo", status=StatusLeitura.LIDO)
                session.add_all([autor, genero, livro])
                session.flush()
                self.assertEqual((autor.id, genero.id, livro.id), (22, 11, 38))

    def test_migracao_rejeita_destino_preenchido_sem_alterar_dados(self):
        with tempfile.TemporaryDirectory(prefix="book-vault-copy-test-") as diretorio:
            origem = Path(diretorio) / "origem.db"
            self.criar_origem_sqlite(origem)
            backups = Path(diretorio) / "backups"
            with self.assertRaisesRegex(ValueError, "Destino não está vazio"):
                migracao.migrar_sqlite(origem, self.engine, backups)
            self.assertEqual(len(list(backups.glob("*.db"))), 1)
            self.assertEqual(len(self.api.requisitar("GET", "/generos")), 19)
            self.assertEqual(self.api.requisitar("GET", "/livros")["livros"], [])

    def test_migracao_falha_desfaz_destino_e_bloqueia_escritas_na_origem(self):
        database.Base.metadata.drop_all(self.engine)  # Apenas o banco descartável.
        with tempfile.TemporaryDirectory(prefix="book-vault-copy-test-") as diretorio:
            origem = Path(diretorio) / "origem.db"
            self.criar_origem_sqlite(origem)

            def falhar(*args):
                with closing(sqlite3.connect(origem, timeout=0)) as writer:
                    with self.assertRaises(sqlite3.OperationalError):
                        writer.execute("INSERT INTO autores VALUES (99, 'Bloqueado', 'bloqueado')")
                raise ValueError("divergência simulada")

            with patch.object(migracao, "conferir_registros", side_effect=falhar):
                with self.assertRaisesRegex(ValueError, "divergência simulada"):
                    migracao.migrar_sqlite(origem, self.engine, Path(diretorio) / "backups")
            self.assertEqual(inspect(self.engine).get_table_names(), [])
            with closing(sqlite3.connect(origem)) as connection:
                self.assertEqual(connection.execute("SELECT count(*) FROM autores").fetchone()[0], 3)
