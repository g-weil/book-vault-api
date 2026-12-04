"""Limitação por IP e rota para a instalação atual com um processo Uvicorn."""
from collections import deque
from dataclasses import dataclass
from ipaddress import ip_address
import math
import os
from threading import Lock
import time


RESPOSTA_LIMITE = {
    "description": "Muitas tentativas; aguarde o prazo de Retry-After antes de tentar novamente.",
    "headers": {"Retry-After": {"description": "Espera em segundos.", "schema": {"type": "integer", "minimum": 1}}},
}


@dataclass(frozen=True)
class PoliticaTentativas:
    limite: int
    janela: int

    def __post_init__(self):
        if self.limite < 1 or self.janela < 1:
            raise ValueError("Limite e janela de tentativas devem ser positivos.")


def inteiro_positivo(nome: str, padrao: int) -> int:
    try:
        valor = int(os.environ.get(nome, str(padrao)))
    except ValueError:
        raise ValueError(f"{nome} deve ser um inteiro positivo.") from None
    if valor < 1:
        raise ValueError(f"{nome} deve ser um inteiro positivo.")
    return valor


def politicas_do_ambiente() -> dict[str, PoliticaTentativas]:
    return {
        "/auth/login": PoliticaTentativas(
            inteiro_positivo("BOOK_VAULT_LOGIN_LIMITE", 10),
            inteiro_positivo("BOOK_VAULT_LOGIN_JANELA_SEGUNDOS", 60),
        ),
        "/usuarios": PoliticaTentativas(
            inteiro_positivo("BOOK_VAULT_CADASTRO_LIMITE", 5),
            inteiro_positivo("BOOK_VAULT_CADASTRO_JANELA_SEGUNDOS", 600),
        ),
    }


def normalizar_ip(endereco: str) -> str:
    try:
        ip = ip_address(endereco)
        return str(getattr(ip, "ipv4_mapped", None) or ip)
    except ValueError:
        return endereco


class LimitadorTentativas:
    def __init__(self, politicas=None, *, relogio=time.monotonic, max_chaves=10000):
        if max_chaves < 1:
            raise ValueError("O máximo de chaves deve ser positivo.")
        self.politicas = dict(politicas if politicas is not None else politicas_do_ambiente())
        self.relogio = relogio
        self.max_chaves = max_chaves
        self.registros = {}
        self.ultima_limpeza = float("-inf")
        self.trava = Lock()

    def registrar(self, rota: str, endereco: str) -> int | None:
        """Reserva uma tentativa; devolve segundos de espera quando bloqueada."""
        politica = self.politicas.get(rota)
        if politica is None:
            return None
        chave = (rota, normalizar_ip(endereco))
        with self.trava:
            agora = self.relogio()
            # Limpar dados expirados periodicamente ou antes de ocupar outro slot.
            if agora - self.ultima_limpeza >= 60 or len(self.registros) >= self.max_chaves:
                expiradas = [k for k, fila in self.registros.items()
                             if fila[-1] <= agora - self.politicas[k[0]].janela]
                for k in expiradas:
                    del self.registros[k]
                self.ultima_limpeza = agora
            fila = self.registros.get(chave)
            if fila is None:
                if len(self.registros) >= self.max_chaves:
                    # Não expulsar um IP ainda bloqueado para aceitar novas chaves.
                    libera_em = min(f[-1] + self.politicas[k[0]].janela for k, f in self.registros.items())
                    return max(1, math.ceil(libera_em - agora))
                fila = deque()
                self.registros[chave] = fila
            while fila and fila[0] <= agora - politica.janela:
                fila.popleft()
            if len(fila) >= politica.limite:
                # Rejeições não estendem o prazo nem consomem memória adicional.
                return max(1, math.ceil(fila[0] + politica.janela - agora))
            fila.append(agora)
            return None
