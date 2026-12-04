from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import patch

from limites import LimitadorTentativas, PoliticaTentativas, politicas_do_ambiente


class TestLimites(unittest.TestCase):
    def test_janela_deslizante_e_rejeicao_nao_prolonga_prazo(self):
        tempo = [0.0]
        limite = LimitadorTentativas({"/auth/login": PoliticaTentativas(2, 60)}, relogio=lambda: tempo[0])
        self.assertIsNone(limite.registrar("/auth/login", "127.0.0.1"))
        tempo[0] = 10
        self.assertIsNone(limite.registrar("/auth/login", "127.0.0.1"))
        tempo[0] = 30.1
        self.assertEqual(limite.registrar("/auth/login", "127.0.0.1"), 30)
        tempo[0] = 59.1
        self.assertEqual(limite.registrar("/auth/login", "127.0.0.1"), 1)
        tempo[0] = 60
        self.assertIsNone(limite.registrar("/auth/login", "127.0.0.1"))
        self.assertEqual(limite.registrar("/auth/login", "127.0.0.1"), 10)

    def test_ips_rotas_e_ipv4_mapeado(self):
        limite = LimitadorTentativas({"/auth/login": PoliticaTentativas(1, 60),
                                     "/usuarios": PoliticaTentativas(1, 600)}, relogio=lambda: 0)
        self.assertIsNone(limite.registrar("/auth/login", "127.0.0.1"))
        self.assertEqual(limite.registrar("/auth/login", "::ffff:127.0.0.1"), 60)
        self.assertIsNone(limite.registrar("/auth/login", "127.0.0.2"))
        self.assertIsNone(limite.registrar("/usuarios", "127.0.0.1"))
        self.assertIsNone(limite.registrar("/livros", "127.0.0.1"))
        self.assertEqual(len(limite.registros), 3)

    def test_reserva_concorrente_respeita_o_limite(self):
        limite = LimitadorTentativas({"/auth/login": PoliticaTentativas(3, 60)}, relogio=lambda: 0)
        with ThreadPoolExecutor(max_workers=12) as executor:
            resultados = list(executor.map(lambda _: limite.registrar("/auth/login", "127.0.0.1"), range(30)))
        self.assertEqual(resultados.count(None), 3)
        self.assertEqual(resultados.count(60), 27)

    def test_memoria_limitada_nao_expulsa_bloqueados_e_limpa_expirados(self):
        tempo = [0]
        limite = LimitadorTentativas({"/auth/login": PoliticaTentativas(1, 60)},
                                    relogio=lambda: tempo[0], max_chaves=2)
        limite.registrar("/auth/login", "127.0.0.1")
        limite.registrar("/auth/login", "127.0.0.2")
        self.assertEqual(limite.registrar("/auth/login", "127.0.0.3"), 60)
        self.assertEqual(limite.registrar("/auth/login", "127.0.0.1"), 60)
        self.assertEqual(len(limite.registros), 2)
        tempo[0] = 60
        self.assertIsNone(limite.registrar("/auth/login", "127.0.0.3"))
        self.assertEqual(len(limite.registros), 1)

    def test_padroes_configuracao_e_valores_invalidos(self):
        with patch.dict("os.environ", {}, clear=True):
            politicas = politicas_do_ambiente()
            self.assertEqual(politicas["/auth/login"], PoliticaTentativas(10, 60))
            self.assertEqual(politicas["/usuarios"], PoliticaTentativas(5, 600))
        nomes = ("BOOK_VAULT_LOGIN_LIMITE", "BOOK_VAULT_LOGIN_JANELA_SEGUNDOS",
                 "BOOK_VAULT_CADASTRO_LIMITE", "BOOK_VAULT_CADASTRO_JANELA_SEGUNDOS")
        for nome in nomes:
            for valor in ("0", "-1", "abc", "1.5", ""):
                with self.subTest(nome=nome, valor=valor), patch.dict("os.environ", {nome: valor}, clear=True):
                    with self.assertRaises(ValueError):
                        politicas_do_ambiente()
        with patch.dict("os.environ", {"BOOK_VAULT_LOGIN_LIMITE": "20"}, clear=True):
            self.assertEqual(politicas_do_ambiente()["/auth/login"].limite, 20)

    def test_nova_instancia_inicia_nova_memoria(self):
        politicas = {"/auth/login": PoliticaTentativas(1, 60)}
        primeiro = LimitadorTentativas(politicas, relogio=lambda: 0)
        primeiro.registrar("/auth/login", "127.0.0.1")
        self.assertEqual(primeiro.registrar("/auth/login", "127.0.0.1"), 60)
        segundo = LimitadorTentativas(politicas, relogio=lambda: 0)
        self.assertIsNone(segundo.registrar("/auth/login", "127.0.0.1"))
