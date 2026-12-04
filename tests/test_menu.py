import io
import socket
import threading
import time
import unittest
import shutil
import subprocess
from contextlib import redirect_stdout
from unittest.mock import patch
from urllib.request import urlopen

import uvicorn
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy import select
from sqlalchemy.pool import StaticPool

import menu
import main
from limites import LimitadorTentativas, PoliticaTentativas
from catalogo import carregar_generos
from cliente_api import ClienteAPI, ErroAPI
from database import Base, obter_sessao
from main import app
from models import BibliotecaUsuario, Livro, PapelUsuario, StatusLeitura, Usuario
from senhas import gerar_hash, verificar_senha
from models import SessaoUsuario
from autenticacao import COOKIE, agora, resumo_token


class TestMenu(unittest.TestCase):
    """Exercita entradas do terminal com HTTP real e banco isolado em memória."""

    @classmethod
    def criar_banco_teste(cls):
        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool,
        )

        @event.listens_for(engine, "connect")
        def ativar_chaves(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        return engine

    @classmethod
    def setUpClass(cls):
        cls.engine = cls.criar_banco_teste()

        def sessao_teste():
            with Session(cls.engine) as session:
                yield session

        app.dependency_overrides[obter_sessao] = sessao_teste
        cls.socket = socket.socket()
        cls.socket.bind(("127.0.0.1", 0))
        cls.api = ClienteAPI(f"http://127.0.0.1:{cls.socket.getsockname()[1]}")
        # Desliga apenas o lifespan desta instância para não abrir o banco local.
        cls.server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_level="critical", proxy_headers=False))
        cls.thread = threading.Thread(target=cls.server.run, kwargs={"sockets": [cls.socket]}, daemon=True)
        cls.thread.start()
        for _ in range(100):
            if cls.server.started:
                break
            time.sleep(0.05)
        else:
            raise RuntimeError("Servidor de teste não iniciou.")

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        cls.thread.join(timeout=5)
        cls.socket.close()
        app.dependency_overrides.pop(obter_sessao, None)
        cls.engine.dispose()

    def setUp(self):
        # Cenários gerais não misturam validação/CRUD com limiares de produção.
        # Testes específicos abaixo usam limites pequenos e relógio controlado.
        limitador = LimitadorTentativas({"/auth/login": PoliticaTentativas(1000, 60),
                                        "/usuarios": PoliticaTentativas(1000, 600)})
        self.limites_patch = patch.object(main, "limitador_tentativas", limitador)
        self.limites_patch.start()
        self.addCleanup(self.limites_patch.stop)
        Base.metadata.drop_all(self.engine)
        Base.metadata.create_all(self.engine)
        with Session(self.engine) as session, session.begin():
            carregar_generos(session)
        self.api = ClienteAPI(type(self).api.endereco)
        requisitar = self.api.requisitar

        def autenticada(metodo, caminho, dados=None, parametros=None):
            if caminho.startswith(("/livros", "/autores", "/generos")) and not self.api.csrf_token:
                self.autenticar_teste(requisitar)
            return requisitar(metodo, caminho, dados, parametros)
        self.api.requisitar = autenticada

    def autenticar_teste(self, requisitar=None):
        # Credenciais exclusivas do banco descartável; autenticação HTTP real.
        with Session(self.engine) as session, session.begin():
            usuario = session.scalar(select(Usuario).where(Usuario.email_normalizado == "fixture@example.com"))
            if usuario is None:
                session.add(Usuario(nome="Admin teste", email="fixture@example.com", email_normalizado="fixture@example.com",
                                    papel=PapelUsuario.ADMINISTRADOR, ativo=True, senha_hash=gerar_hash("fixture77")))
        (requisitar or self.api.requisitar)("POST", "/auth/login", {"email": "fixture@example.com", "senha": "fixture77"})

    def interagir(self, funcao, entradas):
        saida = io.StringIO()
        with patch("builtins.input", side_effect=entradas), redirect_stdout(saida):
            funcao(self.api)
        return saida.getvalue()

    def cadastrar(self, titulo="O Hobbit", autores=None):
        return self.api.requisitar("POST", "/livros", {
            "titulo": titulo, "autores": autores or ["Tolkien"],
            "genero_ids": [1], "status": "Quero ler",
        })["livro"]

    def test_cadastro_usuario_e_email_duplicado_nao_substitui_senha(self):
        dados = {"nome": "  Pessoa   Teste ", "email": "Pessoa@example.com", "senha": "teste77"}
        resposta = self.api.requisitar("POST", "/usuarios", dados)
        self.assertEqual(set(resposta), {"id", "nome", "email"})
        self.assertEqual(resposta["nome"], "Pessoa Teste")
        with Session(self.engine) as session:
            usuario = session.get(Usuario, resposta["id"])
            self.assertEqual(usuario.papel, PapelUsuario.USUARIO)
            self.assertTrue(usuario.ativo)
            self.assertTrue(verificar_senha(dados["senha"], usuario.senha_hash))
            anterior = usuario.senha_hash
            self.assertEqual(session.scalars(select(BibliotecaUsuario)).all(), [])
        with self.assertRaises(ErroAPI) as contexto:
            self.api.requisitar("POST", "/usuarios", {**dados, "email": "pessoa@EXAMPLE.COM", "senha": "outra77"})
        self.assertEqual(contexto.exception.codigo, 409)
        with Session(self.engine) as session:
            self.assertEqual(len(session.scalars(select(Usuario)).all()), 1)
            self.assertEqual(session.get(Usuario, resposta["id"]).senha_hash, anterior)

    def test_cadastro_usuario_rejeita_dados_e_privilegios_sem_devolver_senha(self):
        import json
        from urllib.error import HTTPError
        from urllib.request import Request
        base = {"nome": "Pessoa", "email": "pessoa@example.com", "senha": "teste77"}
        for mudanca in ({"nome": "   "}, {"email": "invalido"}, {"senha": "curta"},
                        {"senha": " " * 7}, {"senha": "a" * 129}, {"papel": "administrador"},
                        {"ativo": True}, {"senha_hash": "forjado"}):
            with self.subTest(campos=list(mudanca)):
                dados = {**base, **mudanca}
                pedido = Request(self.api.endereco + "/usuarios", data=json.dumps(dados).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
                with self.assertRaises(HTTPError) as contexto:
                    urlopen(pedido, timeout=5)
                self.assertEqual(contexto.exception.code, 422)
                retorno = contexto.exception.read().decode()
                self.assertNotIn(dados["senha"], retorno)
                self.assertNotIn('"input"', retorno)
        with Session(self.engine) as session:
            self.assertEqual(session.scalars(select(Usuario)).all(), [])

    def cliente_autenticacao(self):
        import json
        from http.cookiejar import CookieJar
        from urllib.error import HTTPError
        from urllib.request import build_opener, HTTPCookieProcessor, Request
        jar = CookieJar()
        opener = build_opener(HTTPCookieProcessor(jar))

        def pedir(metodo, caminho, dados=None, headers=None):
            cabecalhos = {"Content-Type": "application/json", **(headers or {})}
            pedido = Request(self.api.endereco + caminho, method=metodo, headers=cabecalhos,
                             data=json.dumps(dados).encode() if dados is not None else None)
            try:
                resposta = opener.open(pedido, timeout=10)
            except HTTPError as erro:
                resposta = erro
            with resposta:
                conteudo = resposta.read()
                return resposta.code, json.loads(conteudo) if conteudo else None, resposta.headers
        return pedir, jar

    def conta_pessoal(self, email):
        self.api.requisitar("POST", "/usuarios", {"nome": "Pessoa", "email": email, "senha": "teste77"})
        pedir, _ = self.cliente_autenticacao()
        codigo, dados, _ = pedir("POST", "/auth/login", {"email": email, "senha": "teste77"},
                                 {"X-BookVault-Client": "book-vault"})
        self.assertEqual(codigo, 200)

        def autenticada(metodo, caminho, corpo=None, headers=None):
            return pedir(metodo, caminho, corpo, {"X-CSRF-Token": dados["csrf_token"], **(headers or {})})
        return autenticada

    def test_limite_login_429_antes_do_hash_e_libera_apos_janela(self):
        self.api.requisitar("POST", "/usuarios", {"nome": "Pessoa", "email": "limite@example.com", "senha": "teste77"})
        pedir, _ = self.cliente_autenticacao()
        tempo = [0.0]
        limite = LimitadorTentativas({"/auth/login": PoliticaTentativas(2, 60)}, relogio=lambda: tempo[0])
        headers = {"X-BookVault-Client": "book-vault"}
        errada = {"email": "limite@example.com", "senha": "errada77"}
        correta = {**errada, "senha": "teste77"}
        with patch.object(main, "limitador_tentativas", limite):
            self.assertEqual(pedir("POST", "/auth/login", errada, headers)[0], 401)
            self.assertEqual(pedir("POST", "/auth/login", errada, headers)[0], 401)
            with patch("autenticacao.verificar_senha") as verificar:
                codigo, corpo, resposta = pedir("POST", "/auth/login", correta, headers)
                self.assertEqual(codigo, 429)
                verificar.assert_not_called()
            self.assertEqual(resposta["Retry-After"], "60")
            self.assertEqual(resposta["Cache-Control"], "no-store")
            self.assertNotIn("limite@example.com", str(corpo))
            tempo[0] = 30
            self.assertEqual(pedir("POST", "/auth/login", correta, headers)[2]["Retry-After"], "30")
            tempo[0] = 60
            self.assertEqual(pedir("POST", "/auth/login", correta, headers)[0], 200)
            self.assertEqual(pedir("POST", "/auth/login", correta, headers)[0], 200)
            self.assertEqual(pedir("POST", "/auth/login", correta, headers)[0], 429)
            # Bloquear novas autenticações não revoga sessões nem bloqueia saída.
            codigo, sessao, _ = pedir("GET", "/auth/me")
            self.assertEqual(codigo, 200)
            self.assertEqual(pedir("POST", "/auth/logout", headers={"X-CSRF-Token": sessao["csrf_token"]})[0], 204)
            self.assertEqual(pedir("GET", "/health")[0], 200)

    def test_limite_cadastro_validacao_conta_e_headers_nao_burlam_ip(self):
        pedir, _ = self.cliente_autenticacao()
        tempo = [0]
        limite = LimitadorTentativas({"/usuarios": PoliticaTentativas(2, 600)}, relogio=lambda: tempo[0])
        dados = {"nome": "Pessoa", "email": "a@example.com", "senha": "teste77"}
        with patch.object(main, "limitador_tentativas", limite):
            self.assertEqual(pedir("POST", "/usuarios", {**dados, "email": "invalido"})[0], 422)
            self.assertEqual(pedir("POST", "/usuarios", dados)[0], 201)
            for ip_falso in ("203.0.113.1", "198.51.100.2"):
                codigo, _, headers = pedir("POST", "/usuarios", {**dados, "email": "b@example.com"}, {"X-Forwarded-For": ip_falso, "X-Real-IP": ip_falso})
                self.assertEqual(codigo, 429)
                self.assertEqual(headers["Retry-After"], "600")
            with Session(self.engine) as session:
                self.assertEqual(len(session.scalars(select(Usuario)).all()), 1)
            tempo[0] = 600
            self.assertEqual(pedir("POST", "/usuarios", {**dados, "email": "b@example.com"})[0], 201)
            with Session(self.engine) as session:
                self.assertEqual(len(session.scalars(select(Usuario)).all()), 2)

    def test_limite_cadastros_concorrentes_e_rotas_separadas(self):
        from concurrent.futures import ThreadPoolExecutor
        tempo = [0]
        limite = LimitadorTentativas({"/usuarios": PoliticaTentativas(1, 600),
                                     "/auth/login": PoliticaTentativas(2, 60)}, relogio=lambda: tempo[0])
        def cadastrar_indice(i):
            pedir, _ = self.cliente_autenticacao()
            return pedir("POST", "/usuarios", {"nome": "Pessoa", "email": f"p{i}@example.com", "senha": "teste77"})[0]
        with patch.object(main, "limitador_tentativas", limite):
            with ThreadPoolExecutor(max_workers=2) as executor:
                self.assertEqual(sorted(executor.map(cadastrar_indice, (1, 2))), [201, 429])
            pedir, _ = self.cliente_autenticacao()
            # O limite de cadastro não consome o limite separado do login.
            self.assertEqual(pedir("POST", "/auth/login", {"email": "ausente@example.com", "senha": "teste77"},
                                   {"X-BookVault-Client": "book-vault"})[0], 401)
        with Session(self.engine) as session:
            self.assertEqual(len(session.scalars(select(Usuario)).all()), 1)

    def test_limpeza_remove_so_expiradas_inclusive_fronteira_sem_alterar_dados(self):
        from datetime import datetime, timedelta, timezone
        from database import transacao_escrita
        from limpar_sessoes import limpar_sessoes_expiradas
        self.cadastrar()
        conta_antes = self.api.requisitar("GET", "/auth/me")
        corte = datetime.now(timezone.utc)
        with Session(self.engine) as session, session.begin():
            dono = session.scalar(select(Usuario))
            outra = Usuario(nome="Outra", email="outra@example.com", email_normalizado="outra@example.com",
                            ativo=True, senha_hash=gerar_hash("outra77"))
            session.add(outra)
            session.flush()
            session.add_all([
                SessaoUsuario(usuario_id=dono.id, token_hash="a" * 64, expira_em=corte-timedelta(seconds=1)),
                SessaoUsuario(usuario_id=outra.id, token_hash="b" * 64, expira_em=corte),
                SessaoUsuario(usuario_id=dono.id, token_hash="c" * 64, expira_em=corte+timedelta(seconds=1)),
                SessaoUsuario(usuario_id=outra.id, token_hash="d" * 64, expira_em=corte+timedelta(hours=1)),
            ])
        def snapshot():
            with self.engine.connect() as conn:
                return {t.name: conn.execute(select(t).order_by(*t.primary_key.columns)).mappings().all()
                        for t in Base.metadata.sorted_tables if t.name != "sessoes_usuario"}
        antes = snapshot()
        with Session(self.engine) as session, transacao_escrita(session):
            # Mesmo instante em UTC-3 deve produzir o mesmo corte.
            self.assertEqual(limpar_sessoes_expiradas(session, corte.astimezone(timezone(timedelta(hours=-3)))), 2)
        with Session(self.engine) as session, transacao_escrita(session):
            self.assertEqual(limpar_sessoes_expiradas(session, corte), 0)
        self.assertEqual(snapshot(), antes)
        with Session(self.engine) as session:
            hashes = set(session.scalars(select(SessaoUsuario.token_hash)).all())
            self.assertNotIn("a" * 64, hashes)
            self.assertNotIn("b" * 64, hashes)
            self.assertTrue({"c" * 64, "d" * 64}.issubset(hashes))
        self.assertEqual(self.api.requisitar("GET", "/auth/me"), conta_antes)

    def test_limpeza_rollback_e_referencia_sem_fuso(self):
        from datetime import datetime, timedelta, timezone
        from database import transacao_escrita
        from limpar_sessoes import limpar_sessoes_expiradas
        corte = datetime.now(timezone.utc)
        with Session(self.engine) as session, session.begin():
            # Teste transacional direto: não compartilhar a conexão SQLite
            # com a finalização de uma requisição HTTP em outra thread.
            dono = Usuario(nome="Teste rollback", email="rollback@example.com",
                           email_normalizado="rollback@example.com", ativo=False)
            session.add(dono)
            session.flush()
            session.add(SessaoUsuario(usuario_id=dono.id, token_hash="e" * 64, expira_em=corte-timedelta(days=1)))
        with self.assertRaises(ValueError):
            with Session(self.engine) as session, transacao_escrita(session):
                self.assertEqual(limpar_sessoes_expiradas(session, corte), 1)
                raise ValueError("Falha simulada: desfazer exclusão.")
        with self.assertRaises(ValueError):
            with Session(self.engine) as session, transacao_escrita(session):
                limpar_sessoes_expiradas(session, corte.replace(tzinfo=None))
        with Session(self.engine) as session:
            self.assertIsNotNone(session.scalar(select(SessaoUsuario).where(SessaoUsuario.token_hash == "e" * 64)))

    def test_login_valido_limpa_expiradas_e_preserva_outro_dispositivo(self):
        from datetime import datetime, timedelta, timezone
        self.cadastrar()
        corte = datetime.now(timezone.utc)
        with Session(self.engine) as session, session.begin():
            dono = session.scalar(select(Usuario))
            session.add_all([
                SessaoUsuario(usuario_id=dono.id, token_hash="a" * 64, expira_em=corte-timedelta(seconds=1)),
                SessaoUsuario(usuario_id=dono.id, token_hash="c" * 64, expira_em=corte+timedelta(hours=1)),
            ])
        with self.assertRaises(ErroAPI) as erro:
            self.api.requisitar("POST", "/auth/login", {"email": "fixture@example.com", "senha": "errada77"})
        self.assertEqual(erro.exception.codigo, 401)
        with Session(self.engine) as session:
            self.assertIsNotNone(session.scalar(select(SessaoUsuario).where(SessaoUsuario.token_hash == "a" * 64)))
        with patch("autenticacao.agora", return_value=corte):
            resposta = self.api.requisitar("POST", "/auth/login", {"email": "fixture@example.com", "senha": "fixture77"})
        self.assertEqual(datetime.fromisoformat(resposta["expira_em"]), corte+timedelta(hours=24))
        with Session(self.engine) as session:
            hashes = set(session.scalars(select(SessaoUsuario.token_hash)).all())
            self.assertNotIn("a" * 64, hashes)
            self.assertIn("c" * 64, hashes)
            self.assertEqual(len(hashes), 2)
        self.assertEqual(len(self.api.requisitar("GET", "/livros")["livros"]), 1)

    def test_inicializacao_limpa_expiradas_sem_invalidar_sessao_valida(self):
        import asyncio
        import database
        from datetime import datetime, timedelta, timezone
        from sqlalchemy.orm import sessionmaker
        self.cadastrar()
        conta_antes = self.api.requisitar("GET", "/auth/me")
        with Session(self.engine) as session, session.begin():
            dono = session.scalar(select(Usuario))
            session.add(SessaoUsuario(usuario_id=dono.id, token_hash="a" * 64,
                                     expira_em=datetime.now(timezone.utc)-timedelta(days=1)))
        async def iniciar():
            async with main.lifespan(main.app):
                pass
        with patch.object(database, "engine", self.engine), patch.object(main, "SessionLocal", sessionmaker(bind=self.engine)):
            asyncio.run(iniciar())
            asyncio.run(iniciar())
        with Session(self.engine) as session:
            self.assertIsNone(session.scalar(select(SessaoUsuario).where(SessaoUsuario.token_hash == "a" * 64)))
        self.assertEqual(self.api.requisitar("GET", "/auth/me"), conta_antes)
        self.assertEqual(len(self.api.requisitar("GET", "/livros")["livros"]), 1)

    def test_rotas_exigem_sessao_e_csrf_sem_expor_biblioteca(self):
        pedir, _ = self.cliente_autenticacao()
        for caminho in ("/livros", "/autores", "/generos"):
            self.assertEqual(pedir("GET", caminho)[0], 401)
        dados = {"titulo": "Privado", "autores": ["Autora"], "genero_ids": [1], "status": "Lendo"}
        for metodo, caminho, corpo in (("POST", "/livros", dados),
                ("PATCH", "/livros/1", {"titulo": "Outro"}),
                ("PATCH", "/livros/1/status", {"status": "Lido"}),
                ("DELETE", "/livros/1", None), ("POST", "/autores", {"nome": "Outro"})):
            self.assertEqual(pedir(metodo, caminho, corpo)[0], 401)
        pessoa = self.conta_pessoal("a@example.com")
        self.assertEqual(pessoa("POST", "/livros", dados, {"X-CSRF-Token": "errado"})[0], 403)
        self.assertEqual(pessoa("POST", "/livros", dados, {"Origin": "https://outro.example"})[0], 403)
        self.assertEqual(pessoa("GET", "/livros")[1]["livros"], [])

    def test_bibliotecas_compartilham_catalogo_sem_compartilhar_status_ou_edicoes(self):
        primeira = self.conta_pessoal("a@example.com")
        segunda = self.conta_pessoal("b@example.com")
        dados = {"titulo": "Original", "autores": ["Autora"], "genero_ids": [1], "status": "Lendo",
                 "capa_url": "https://example.com/original.jpg"}
        codigo, resultado, _ = primeira("POST", "/livros", dados)
        self.assertEqual(codigo, 201)
        livro_id = resultado["livro"]["id"]
        caminho = f"/livros/{livro_id}"
        self.assertEqual(segunda("GET", "/livros")[1]["livros"], [])
        for metodo, url, corpo in (("PATCH", caminho, {"titulo": "Invasão"}),
                ("PATCH", caminho + "/status", {"status": "Lido"}), ("DELETE", caminho, None)):
            codigo, erro, _ = segunda(metodo, url, corpo)
            self.assertEqual(codigo, 404)
            self.assertNotIn("Original", str(erro))
        codigo, resultado, _ = segunda("POST", "/livros", {**dados, "status": "Quero ler"})
        self.assertEqual(codigo, 201)
        self.assertEqual(resultado["livro"]["id"], livro_id)
        codigo, editado, _ = primeira("PATCH", caminho, {"titulo": "Meu título", "autores": ["Meu autor privado"],
                                                        "genero_ids": [2], "capa_url": None})
        self.assertEqual(codigo, 200)
        self.assertIsNone(editado["autores"][0]["id"])
        self.assertEqual(primeira("PATCH", caminho + "/status", {"status": "Lido"})[0], 200)
        original = segunda("GET", "/livros")[1]["livros"][0]
        self.assertEqual(original["titulo"], "Original")
        self.assertEqual(original["status"], "Quero ler")
        self.assertEqual(original["autores"][0]["nome"], "Autora")
        self.assertEqual(original["capa_url"], dados["capa_url"])
        self.assertEqual([g["id"] for g in original["generos"]], [1])
        self.assertEqual(len(primeira("GET", "/livros?titulo=meu&autor_nome=privado")[1]["livros"]), 1)
        self.assertEqual(segunda("GET", "/livros?titulo=meu")[1]["livros"], [])
        self.assertNotIn("Meu autor privado", str(primeira("GET", "/autores")[1]))
        self.assertEqual(primeira("POST", "/livros", dados)[0], 409)
        self.assertEqual(primeira("DELETE", caminho)[0], 204)
        self.assertEqual(primeira("GET", "/livros")[1]["livros"], [])
        self.assertEqual(len(segunda("GET", "/livros")[1]["livros"]), 1)
        with Session(self.engine) as session:
            self.assertEqual(len(session.scalars(select(Livro)).all()), 1)
            self.assertEqual(len(session.scalars(select(BibliotecaUsuario)).all()), 1)
            self.assertEqual(session.get(Livro, livro_id).status, StatusLeitura.LENDO)

    def test_usuario_comum_nao_corrige_catalogo_e_admin_nao_herda_bibliotecas(self):
        pessoa = self.conta_pessoal("a@example.com")
        codigo, autor, _ = pessoa("POST", "/autores", {"nome": "Compartilhado"})
        self.assertEqual(codigo, 201)
        for metodo, corpo in (("PATCH", {"nome": "Não pode"}), ("DELETE", None)):
            self.assertEqual(pessoa(metodo, f"/autores/{autor['id']}", corpo)[0], 403)
        dados = {"titulo": "Particular", "autores": ["Compartilhado"], "genero_ids": [1], "status": "Lido"}
        livro_id = pessoa("POST", "/livros", dados)[1]["livro"]["id"]
        self.assertEqual(self.api.requisitar("GET", "/livros")["livros"], [])
        with self.assertRaises(ErroAPI) as erro:
            self.api.requisitar("DELETE", f"/livros/{livro_id}")
        self.assertEqual(erro.exception.codigo, 404)
        atualizado = self.api.requisitar("PATCH", f"/autores/{autor['id']}", {"nome": "Correção pública"})
        self.assertEqual(atualizado["id"], autor["id"])

    def test_avaliacao_notas_status_preservacao_e_remocao(self):
        livro = self.cadastrar()
        caminho = f"/livros/{livro['id']}"
        self.assertIsNone(livro["avaliacao"])
        for status in ("Lido", "Relendo"):
            self.api.requisitar("PATCH", caminho + "/status", {"status": status})
            for metade in range(1, 11):
                nota = metade / 2
                atual = self.api.requisitar("PATCH", caminho + "/avaliacao", {"avaliacao": nota})
                self.assertEqual(atual["avaliacao"], nota)
        for status in ("Quero ler", "Lendo", "Abandonado"):
            self.api.requisitar("PATCH", caminho + "/status", {"status": "Lido"})
            self.api.requisitar("PATCH", caminho + "/avaliacao", {"avaliacao": 4.5})
            atual = self.api.requisitar("PATCH", caminho + "/status", {"status": status})
            self.assertEqual(atual["avaliacao"], 4.5)
            with self.assertRaises(ErroAPI) as erro:
                self.api.requisitar("PATCH", caminho + "/avaliacao", {"avaliacao": 3})
            self.assertEqual(erro.exception.codigo, 409)
            self.assertEqual(self.api.requisitar("GET", "/livros")["livros"][0]["avaliacao"], 4.5)
            atual = self.api.requisitar("PATCH", caminho + "/avaliacao", {"avaliacao": None})
            self.assertIsNone(atual["avaliacao"])

    def test_avaliacao_rejeita_notas_invalidas_e_preserva_transacao(self):
        livro = self.cadastrar()
        caminho = f"/livros/{livro['id']}"
        self.api.requisitar("PATCH", caminho + "/status", {"status": "Lido"})
        self.api.requisitar("PATCH", caminho + "/avaliacao", {"avaliacao": 4.5})
        for nota in (0, -0.5, 0.25, 3.51, 5.5, True, "NaN", "Infinity", "4,5", [], {},
                     "3.500000000000000000000000000001"):
            with self.subTest(nota=nota), self.assertRaises(ErroAPI) as erro:
                self.api.requisitar("PATCH", caminho + "/avaliacao", {"avaliacao": nota})
            self.assertEqual(erro.exception.codigo, 422)
        for corpo in ({}, {"avaliacao": 4, "usuario_id": 123}, {"avaliacao": 4, "status": "Lido"}):
            with self.assertRaises(ErroAPI) as erro:
                self.api.requisitar("PATCH", caminho + "/avaliacao", corpo)
            self.assertEqual(erro.exception.codigo, 422)
        atual = self.api.requisitar("PATCH", caminho, {"titulo": "Minha correção"})
        self.assertEqual(atual["avaliacao"], 4.5)
        self.assertEqual(atual["status"], "Lido")

    def test_avaliacoes_sao_particulares_e_exigem_autenticacao(self):
        primeira = self.conta_pessoal("nota-a@example.com")
        segunda = self.conta_pessoal("nota-b@example.com")
        dados = {"titulo": "Compartilhado", "autores": ["Autora"], "genero_ids": [1], "status": "Lido"}
        livro_id = primeira("POST", "/livros", dados)[1]["livro"]["id"]
        caminho = f"/livros/{livro_id}/avaliacao"
        self.assertEqual(segunda("PATCH", caminho, {"avaliacao": 2})[0], 404)
        pedir, _ = self.cliente_autenticacao()
        self.assertEqual(pedir("PATCH", caminho, {"avaliacao": 2})[0], 401)
        self.assertEqual(primeira("PATCH", caminho, {"avaliacao": 2}, {"X-CSRF-Token": "incorreto"})[0], 403)
        self.assertEqual(segunda("POST", "/livros", dados)[1]["livro"]["id"], livro_id)
        self.assertEqual(primeira("PATCH", caminho, {"avaliacao": 5})[0], 200)
        self.assertEqual(segunda("PATCH", caminho, {"avaliacao": 2.5})[0], 200)
        self.assertEqual(primeira("GET", "/livros")[1]["livros"][0]["avaliacao"], 5)
        self.assertEqual(segunda("GET", "/livros")[1]["livros"][0]["avaliacao"], 2.5)
        self.assertEqual(primeira("PATCH", caminho, {"avaliacao": None})[0], 200)
        self.assertEqual(segunda("GET", "/livros")[1]["livros"][0]["avaliacao"], 2.5)

    def test_migracao_avaliacao_aditiva_preserva_dados_e_rejeita_sql_invalido(self):
        import database
        from sqlalchemy.exc import IntegrityError
        with self.engine.begin() as connection:
            BibliotecaUsuario.__table__.drop(connection)
            connection.exec_driver_sql("CREATE TABLE biblioteca_usuario (id INTEGER PRIMARY KEY, usuario_id INTEGER NOT NULL REFERENCES usuarios(id), livro_id INTEGER NOT NULL REFERENCES livros(id), status VARCHAR NOT NULL, adicionado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL, personalizacoes JSON NOT NULL)")
        with Session(self.engine) as session, session.begin():
            session.add(Usuario(id=41, nome="Anterior", email="antes@example.com", email_normalizado="antes@example.com"))
            session.add(Livro(id=47, titulo="Preservado", titulo_normalizado="preservado", status=StatusLeitura.LIDO))
        with self.engine.begin() as connection:
            connection.exec_driver_sql("INSERT INTO biblioteca_usuario (id,usuario_id,livro_id,status,personalizacoes) VALUES (51,41,47,'Lido','{}')")
        with patch.object(database, "engine", self.engine):
            database.preparar_banco()
            database.preparar_banco()
        with Session(self.engine) as session:
            entrada = session.get(BibliotecaUsuario, 51)
            self.assertIsNone(entrada.avaliacao)
            self.assertEqual((entrada.usuario_id, entrada.livro_id, entrada.status), (41, 47, StatusLeitura.LIDO))
        for valor in ("0", "3.51", "5.5"):
            with self.assertRaises(IntegrityError):
                with self.engine.begin() as connection:
                    connection.exec_driver_sql(f"UPDATE biblioteca_usuario SET avaliacao={valor} WHERE id=51")
        with self.engine.begin() as connection:
            connection.exec_driver_sql("UPDATE biblioteca_usuario SET avaliacao=4.5 WHERE id=51")
        with patch.object(database, "engine", self.engine):
            database.preparar_banco()
        with Session(self.engine) as session:
            self.assertEqual(float(session.get(BibliotecaUsuario, 51).avaliacao), 4.5)

    def test_login_me_logout_cookie_hash_e_revogacao(self):
        dados = {"nome": "Pessoa", "email": "pessoa@example.com", "senha": "teste77"}
        self.api.requisitar("POST", "/usuarios", dados)
        pedir, jar = self.cliente_autenticacao()
        codigo, login, headers = pedir("POST", "/auth/login", {"email": "Pessoa@example.com", "senha": dados["senha"]},
                                       {"X-BookVault-Client": "book-vault"})
        self.assertEqual(codigo, 200)
        cookie = headers["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=lax", cookie)
        self.assertIn("Max-Age=86400", cookie)
        self.assertEqual(headers["Cache-Control"], "no-store")
        token = next(c.value for c in jar if c.name == COOKIE)
        self.assertNotIn(token, str(login))
        self.assertNotIn(dados["senha"], str(login))
        with Session(self.engine) as session:
            registro = session.scalar(select(SessaoUsuario))
            self.assertEqual(registro.token_hash, resumo_token(token))
            self.assertNotEqual(registro.token_hash, token)
        codigo, conta, _ = pedir("GET", "/auth/me")
        self.assertEqual(codigo, 200)
        self.assertEqual(conta, login)
        self.assertEqual(pedir("POST", "/auth/logout")[0], 403)
        self.assertEqual(pedir("POST", "/auth/logout", headers={"X-CSRF-Token": "invalido"})[0], 403)
        self.assertEqual(pedir("GET", "/auth/me")[0], 200)
        codigo, corpo, headers = pedir("POST", "/auth/logout", headers={"X-CSRF-Token": login["csrf_token"]})
        self.assertEqual(codigo, 204)
        self.assertIsNone(corpo)
        self.assertIn("Max-Age=0", headers["Set-Cookie"])
        self.assertEqual(pedir("GET", "/auth/me")[0], 401)
        self.assertEqual(pedir("GET", "/auth/me", headers={"Cookie": f"{COOKIE}={token}"})[0], 401)

    def test_login_invalido_origem_csrf_e_conta_desativada(self):
        dados = {"nome": "Pessoa", "email": "pessoa@example.com", "senha": "teste77"}
        self.api.requisitar("POST", "/usuarios", dados)
        pedir, _ = self.cliente_autenticacao()
        credenciais = {"email": dados["email"], "senha": dados["senha"]}
        self.assertEqual(pedir("GET", "/auth/me")[0], 401)
        self.assertEqual(pedir("POST", "/auth/login", credenciais)[0], 403)
        codigo, erro, _ = pedir("POST", "/auth/login", {**credenciais, "campo_extra": "teste77"})
        self.assertEqual(codigo, 422)
        self.assertNotIn("teste77", str(erro))
        headers = {"X-BookVault-Client": "book-vault"}
        self.assertEqual(pedir("POST", "/auth/login", credenciais, {**headers, "Origin": "https://outro.example"})[0], 403)
        self.assertEqual(pedir("POST", "/auth/login", credenciais, {**headers, "Sec-Fetch-Site": "cross-site"})[0], 403)
        codigo, invalida, _ = pedir("POST", "/auth/login", {**credenciais, "senha": "errada77"}, headers)
        self.assertEqual(codigo, 401)
        codigo, ausente, _ = pedir("POST", "/auth/login", {**credenciais, "email": "ausente@example.com"}, headers)
        self.assertEqual(codigo, 401)
        self.assertEqual(ausente, invalida)
        with Session(self.engine) as session, session.begin():
            session.scalar(select(Usuario)).ativo = False
        self.assertEqual(pedir("POST", "/auth/login", credenciais, headers)[0], 401)
        with Session(self.engine) as session:
            self.assertEqual(session.scalars(select(SessaoUsuario)).all(), [])

    def test_sessao_rotacao_expiracao_e_revogacao_por_desativacao(self):
        from datetime import timedelta
        dados = {"nome": "Pessoa", "email": "pessoa@example.com", "senha": "teste77"}
        self.api.requisitar("POST", "/usuarios", dados)
        pedir, jar = self.cliente_autenticacao()
        credenciais = {"email": dados["email"], "senha": dados["senha"]}
        header = {"X-BookVault-Client": "book-vault"}
        self.assertEqual(pedir("POST", "/auth/login", credenciais, header)[0], 200)
        anterior = next(c.value for c in jar if c.name == COOKIE)
        self.assertEqual(pedir("POST", "/auth/login", credenciais, header)[0], 200)
        novo = next(c.value for c in jar if c.name == COOKIE)
        self.assertNotEqual(anterior, novo)
        outro, _ = self.cliente_autenticacao()
        self.assertEqual(outro("GET", "/auth/me", headers={"Cookie": f"{COOKIE}={anterior}"})[0], 401)
        with Session(self.engine) as session, session.begin():
            session.scalar(select(SessaoUsuario)).expira_em = agora() - timedelta(seconds=1)
        self.assertEqual(pedir("GET", "/auth/me")[0], 401)
        self.assertEqual(pedir("POST", "/auth/login", credenciais, header)[0], 200)
        with Session(self.engine) as session, session.begin():
            session.scalar(select(Usuario)).ativo = False
        self.assertEqual(pedir("GET", "/auth/me")[0], 401)

    def test_manter_conectado_prazos_absolutos_expiracao_e_logout(self):
        from datetime import datetime, timedelta, timezone
        from autenticacao import COOKIE
        dados = {"nome": "Pessoa", "email": "lembrar@example.com", "senha": "teste77"}
        self.api.requisitar("POST", "/usuarios", dados)
        instante = datetime(2030, 1, 1, tzinfo=timezone.utc)
        for opcao, dias in ((None, 1), (False, 1), (True, 30)):
            with self.subTest(manter_conectado=opcao):
                pedir, jar = self.cliente_autenticacao()
                corpo = {"email": dados["email"], "senha": dados["senha"]}
                if opcao is not None:
                    corpo["manter_conectado"] = opcao
                with patch("autenticacao.agora", return_value=instante):
                    codigo, login, headers = pedir("POST", "/auth/login", corpo, {"X-BookVault-Client": "book-vault"})
                self.assertEqual(codigo, 200)
                vencimento = instante + timedelta(days=dias)
                self.assertEqual(datetime.fromisoformat(login["expira_em"]), vencimento)
                self.assertIn(f"Max-Age={dias * 86400}", headers["Set-Cookie"])
                token = next(c.value for c in jar if c.name == COOKIE)
                # Um dia depois de entrar, a leitura não renova o prazo.
                with patch("autenticacao.agora", return_value=vencimento-timedelta(seconds=1)):
                    self.assertEqual(pedir("GET", "/auth/me")[1]["expira_em"], login["expira_em"])
                with patch("autenticacao.agora", return_value=vencimento):
                    self.assertEqual(pedir("GET", "/auth/me")[0], 401)
                with patch("autenticacao.agora", return_value=instante):
                    self.assertEqual(pedir("POST", "/auth/logout", headers={"X-CSRF-Token": login["csrf_token"]})[0], 204)
                    self.assertEqual(pedir("GET", "/auth/me", headers={"Cookie": f"{COOKIE}={token}"})[0], 401)
        pedir, _ = self.cliente_autenticacao()
        for invalida in ("true", 1, None, [], {}):
            self.assertEqual(pedir("POST", "/auth/login", {
                "email": dados["email"], "senha": dados["senha"], "manter_conectado": invalida,
            }, {"X-BookVault-Client": "book-vault"})[0], 422)

    def test_cookie_https_e_contas_distintas(self):
        dados = {"nome": "Pessoa", "email": "pessoa@example.com", "senha": "teste77"}
        primeira = self.api.requisitar("POST", "/usuarios", dados)
        segunda = self.api.requisitar("POST", "/usuarios", {**dados, "email": "outra@example.com"})
        pedir, _ = self.cliente_autenticacao()
        outro, _ = self.cliente_autenticacao()
        header = {"X-BookVault-Client": "book-vault"}
        for cliente, email, id_esperado in ((pedir, dados["email"], primeira["id"]), (outro, "outra@example.com", segunda["id"])):
            codigo, corpo, _ = cliente("POST", "/auth/login", {"email": email, "senha": dados["senha"]}, header)
            self.assertEqual(codigo, 200)
            self.assertEqual(corpo["usuario"]["id"], id_esperado)
            self.assertEqual(cliente("GET", "/auth/me")[1]["usuario"]["id"], id_esperado)
        with patch.dict("os.environ", {"BOOK_VAULT_COOKIE_SECURE": "true"}):
            _, _, headers = pedir("POST", "/auth/login", {"email": dados["email"], "senha": dados["senha"]}, header)
        self.assertIn("Secure", headers["Set-Cookie"])

    def test_cadastro_validacao_e_autor_desconhecido(self):
        saida = self.interagir(menu.cadastrar_livro, ["  O Hobbit ", "", "999", "1,2", "9", "2"])
        self.assertIn("Gêneros disponíveis", saida)
        livro = self.api.requisitar("GET", "/livros")["livros"][0]
        self.assertEqual(livro["autores"][0]["nome"], "Autor desconhecido")
        self.assertEqual(livro["status"], "Lendo")
        self.assertEqual(len(livro["generos"]), 2)

    def test_duplicidade_pergunta_antes_de_alterar(self):
        self.cadastrar()
        self.interagir(menu.cadastrar_livro, ["O Hobbit", "Tolkien", "1", "3", "n"])
        self.assertEqual(self.api.requisitar("GET", "/livros")["livros"][0]["status"], "Quero ler")
        self.interagir(menu.cadastrar_livro, ["O Hobbit", "Tolkien", "1", "3", "s", "4"])
        self.assertEqual(self.api.requisitar("GET", "/livros")["livros"][0]["status"], "Relendo")

    def test_duplicidade_com_mesmo_status_nao_oferece_alteracao(self):
        self.cadastrar()
        saida = self.interagir(menu.cadastrar_livro, ["O Hobbit", "Tolkien", "1", "1"])
        self.assertIn("já possui esse mesmo status", saida)
        with self.assertRaises(ErroAPI) as erro:
            self.cadastrar()
        self.assertEqual(erro.exception.codigo, 409)
        self.assertIn("já possui esse mesmo status", str(erro.exception))
        livros = self.api.requisitar("GET", "/livros")["livros"]
        self.assertEqual(len(livros), 1)
        self.assertEqual(livros[0]["status"], "Quero ler")

    def test_busca_nome_parcial_e_selecao_por_id(self):
        livro = self.cadastrar(autores=["José Saramago"])
        self.cadastrar("Outro livro", ["Outro autor"])
        id_autor = str(livro["autores"][0]["id"])
        saida = self.interagir(menu.buscar_por_autor, ["JOSÉ", id_autor])
        self.assertIn("O Hobbit", saida)
        self.assertNotIn("Outro livro", saida)

    def test_edicao_preserva_brancos_e_substitui_generos(self):
        livro = self.cadastrar()
        self.interagir(menu.editar_livro, [str(livro["id"]), "Novo título", "", "2", "s"])
        atual = self.api.requisitar("GET", "/livros")["livros"][0]
        self.assertEqual(atual["titulo"], "Novo título")
        self.assertEqual(atual["autores"], livro["autores"])
        self.assertEqual([g["id"] for g in atual["generos"]], [2])
        self.assertEqual(atual["status"], livro["status"])

    def test_cancelar_e_confirmar_exclusao(self):
        livro = self.cadastrar()
        self.interagir(menu.excluir_livro, [str(livro["id"]), "n"])
        self.assertEqual(len(self.api.requisitar("GET", "/livros")["livros"]), 1)
        self.interagir(menu.excluir_livro, [str(livro["id"]), "s"])
        self.assertEqual(self.api.requisitar("GET", "/livros")["livros"], [])
        self.assertEqual(len(self.api.requisitar("GET", "/autores")), 1)

    def test_gerenciamento_autores_e_recusa_de_exclusao(self):
        self.interagir(menu.gerenciar_autores, ["2", "Autor novo", "3", "novo", "1", "Nome corrigido", "s", "0"])
        self.assertEqual(self.api.requisitar("GET", "/autores")[0]["nome"], "Nome corrigido")
        self.cadastrar(autores=["Nome corrigido"])
        saida = self.interagir(menu.gerenciar_autores, ["4", "", "1", "s", "0"])
        self.assertIn("livros vinculados", saida)
        self.assertEqual(len(self.api.requisitar("GET", "/autores")), 1)

    def test_erros_api_e_conexao(self):
        self.api.requisitar("POST", "/autores", {"nome": "Autor"})
        with self.assertRaises(ErroAPI) as erro:
            self.api.requisitar("POST", "/autores", {"nome": "autor"})
        self.assertEqual(erro.exception.codigo, 409)
        with socket.socket() as sem_servidor:
            sem_servidor.bind(("127.0.0.1", 0))
            cliente = ClienteAPI(f"http://127.0.0.1:{sem_servidor.getsockname()[1]}")
            with self.assertRaises(ConnectionError):
                cliente.requisitar("GET", "/livros")

    def test_menu_opcao_invalida_e_saida(self):
        saida = self.interagir(menu.executar, ["9", "2", "0"])
        self.assertIn("Opção inválida", saida)
        self.assertIn("Sua biblioteca está vazia", saida)
        self.assertIn("Até a próxima", saida)

    def test_menu_login_oculto_e_saida_revoga_sessao(self):
        self.api.requisitar("GET", "/generos")
        saida = io.StringIO()
        with patch("menu.ClienteAPI", return_value=self.api), \
             patch("builtins.input", side_effect=["fixture@example.com", "0"]), \
             patch("getpass.getpass", return_value="fixture77"), redirect_stdout(saida):
            menu.executar()
        self.assertNotIn("fixture77", saida.getvalue())
        with self.assertRaises(ErroAPI) as erro:
            self.api.requisitar("GET", "/auth/me")
        self.assertEqual(erro.exception.codigo, 401)

    def test_busca_titulo_parcial_e_combinacao_com_autor(self):
        primeiro = self.cadastrar("Saga Volume 1", ["Autor A"])
        self.cadastrar("Saga Volume 2", ["Autor A"])
        self.cadastrar("Saga Volume 1", ["Autor B"])
        self.cadastrar("100% Outro", ["Autor B"])
        resultado = self.api.requisitar("GET", "/livros", parametros={"titulo": "  SAGA   VOLUME "})
        self.assertEqual(len(resultado["livros"]), 3)
        resultado = self.api.requisitar("GET", "/livros", parametros={
            "titulo": "saga", "autor_id": primeiro["autores"][0]["id"],
        })
        self.assertEqual(len(resultado["livros"]), 2)
        resultado = self.api.requisitar("GET", "/livros", parametros={"titulo": "%"})
        self.assertEqual([livro["titulo"] for livro in resultado["livros"]], ["100% Outro"])
        resultado = self.api.requisitar("GET", "/livros", parametros={"titulo": "inexistente"})
        self.assertEqual(resultado["livros"], [])
        for titulo in ("", "   "):
            with self.assertRaises(ErroAPI) as erro:
                self.api.requisitar("GET", "/livros", parametros={"titulo": titulo})
            self.assertEqual(erro.exception.codigo, 422)

    def test_capa_opcional_validacao_edicao_e_remocao(self):
        livro = self.cadastrar()
        self.assertIsNone(livro["capa_url"])
        caminho = f"/livros/{livro['id']}"
        capa = "https://example.com/capa.jpg"
        atualizado = self.api.requisitar("PATCH", caminho, {"capa_url": capa})
        self.assertEqual(atualizado["capa_url"], capa)
        atualizado = self.api.requisitar("PATCH", caminho, {"titulo": "Título corrigido"})
        self.assertEqual(atualizado["capa_url"], capa)
        for invalida in ("javascript:alert(1)", "file:///capa.jpg", "não é uma URL", 123):
            with self.assertRaises(ErroAPI) as erro:
                self.api.requisitar("PATCH", caminho, {"capa_url": invalida})
            self.assertEqual(erro.exception.codigo, 422)
        for vazia in ("", None):
            atualizado = self.api.requisitar("PATCH", caminho, {"capa_url": vazia})
            self.assertIsNone(atualizado["capa_url"])
        resposta = self.api.requisitar("POST", "/livros", {
            "titulo": "Livro com capa", "autores": [], "genero_ids": [1],
            "status": "Lendo", "capa_url": capa,
        })
        self.assertEqual(resposta["livro"]["capa_url"], capa)

    def test_pagina_e_arquivos_estaticos(self):
        for caminho, tipo in (("/", "text/html"), ("/static/styles.css", "text/css"),
                              ("/static/app.js", "javascript"), ("/static/livro.svg", "image/svg+xml")):
            with urlopen(self.api.endereco + caminho) as resposta:
                self.assertEqual(resposta.status, 200)
                self.assertIn(tipo, resposta.headers["Content-Type"])
                self.assertEqual(resposta.headers["Cache-Control"], "no-cache")
                self.assertTrue(resposta.read())

    @unittest.skipUnless(shutil.which("node"), "Node.js não instalado; necessário apenas para este teste de JavaScript.")
    def test_cadastro_frontend_eventos_e_http_real(self):
        import os
        self.api.requisitar("GET", "/generos")
        env = os.environ.copy()
        env["BOOK_VAULT_TEST_COOKIE"] = "; ".join(f"{c.name}={c.value}" for c in self.api.cookies)
        env["BOOK_VAULT_TEST_CSRF"] = self.api.csrf_token
        resultado = subprocess.run(
            [shutil.which("node"), "tests/frontend_cadastro.cjs", self.api.endereco],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, env=env,
        )
        self.assertEqual(resultado.returncode, 0, resultado.stdout + resultado.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js necessário para os eventos de autenticação do frontend.")
    def test_autenticacao_frontend_eventos_e_http_real(self):
        resultado = subprocess.run(
            [shutil.which("node"), "tests/frontend_autenticacao.cjs", self.api.endereco],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40,
        )
        self.assertEqual(resultado.returncode, 0, resultado.stdout + resultado.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js necessário para os eventos de avaliação do frontend.")
    def test_avaliacoes_frontend_eventos_e_http_real(self):
        resultado = subprocess.run(
            [shutil.which("node"), "tests/frontend_avaliacoes.cjs", self.api.endereco],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40,
        )
        self.assertEqual(resultado.returncode, 0, resultado.stdout + resultado.stderr)


if __name__ == "__main__":
    unittest.main()
