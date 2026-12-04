from typing import Annotated
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, HttpUrl, SecretStr, TypeAdapter, field_serializer, field_validator

from models import PapelUsuario, StatusLeitura
from senhas import validar_senha


class UsuarioCadastro(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    nome: str = Field(min_length=1, max_length=120)
    email: EmailStr = Field(max_length=320)
    senha: SecretStr = Field(min_length=7, max_length=128)

    @field_validator("nome", mode="before")
    @classmethod
    def preparar_nome(cls, nome: object) -> object:
        return " ".join(nome.split()) if isinstance(nome, str) else nome

    @field_validator("senha")
    @classmethod
    def conferir_senha(cls, senha: SecretStr) -> SecretStr:
        validar_senha(senha.get_secret_value())
        return senha


class UsuarioConsulta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    email: str


class UsuarioLogin(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    email: EmailStr = Field(max_length=320)
    senha: SecretStr = Field(min_length=1, max_length=128)
    manter_conectado: bool = Field(default=False, strict=True, description="Manter a sessão por 30 dias; desmarcado usa 24 horas.")


class UsuarioSessaoConsulta(UsuarioConsulta):
    papel: PapelUsuario


class SessaoConsulta(BaseModel):
    usuario: UsuarioSessaoConsulta
    expira_em: datetime
    csrf_token: str


IdPositivo = Annotated[int, Field(strict=True, gt=0)]


def validar_capa_url(valor):
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise ValueError("Informe uma URL http/https para a capa.")
    valor = valor.strip()
    if not valor:
        return None
    return str(TypeAdapter(HttpUrl).validate_python(valor))


CapaURL = Annotated[str | None, BeforeValidator(validar_capa_url)]


class AutorCadastro(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nome: str = Field(min_length=1)

    @field_validator("nome")
    @classmethod
    def validar_nome(cls, nome: str) -> str:
        if not nome.strip():
            raise ValueError("O nome do autor não pode estar vazio.")
        return nome


class AutorEdicao(AutorCadastro):
    pass


class AutorConsulta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str


class AutorLivroConsulta(AutorConsulta):
    # Autores de uma personalização podem não existir no catálogo público.
    id: int | None = None


class GeneroConsulta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str


class EntradaStatus(BaseModel):
    status: StatusLeitura = Field(
        description="Escolha: Quero ler, Lendo, Lido, Relendo ou Abandonado."
    )

    @field_validator("status", mode="before")
    @classmethod
    def validar_status(cls, status: object) -> object:
        if status not in [opcao.value for opcao in StatusLeitura]:
            raise ValueError(
                "Status inválido: essa opção não existe. Escolha uma das opções: "
                "Quero ler, Lendo, Lido, Relendo ou Abandonado."
            )
        return status


class LivroStatusAlteracao(EntradaStatus):
    model_config = ConfigDict(extra="forbid")


class LivroCadastro(EntradaStatus):
    capa_url: CapaURL = Field(default=None, description="URL http/https da imagem da capa; opcional.")
    titulo: str = Field(min_length=1)
    autores: list[str] = Field(
        default_factory=list,
        description=(
            "Informe os nomes dos autores. Se nenhum autor for informado, "
            "o livro será cadastrado como Autor desconhecido."
        ),
    )
    genero_ids: list[IdPositivo] = Field(
        min_length=1,
        description="Escolha pelo menos um ID do catálogo retornado por GET /generos.",
    )

    @field_validator("titulo")
    @classmethod
    def validar_titulo(cls, titulo: str) -> str:
        titulo = " ".join(titulo.split())
        if not titulo:
            raise ValueError("O título não pode estar vazio.")
        return titulo

    @field_validator("autores")
    @classmethod
    def preparar_autores(cls, autores: list[str]) -> list[str]:
        # Nomes vazios não representam autores. Preservamos os demais para exibição.
        return [nome for nome in autores if nome.strip()]

class LivroEdicao(BaseModel):
    model_config = ConfigDict(extra="forbid")

    capa_url: CapaURL = Field(default=None, description="Omita para manter; vazio ou null remove a capa.")

    titulo: str | None = Field(default=None, min_length=1)
    autores: list[str] | None = Field(
        default=None,
        description="Substitui os autores. Omitir ou enviar lista vazia/nomes em branco preserva os atuais.",
    )
    genero_ids: list[IdPositivo] | None = Field(default=None, min_length=1)

    @field_validator("titulo", "autores", "genero_ids", mode="before")
    @classmethod
    def rejeitar_nulo(cls, valor: object) -> object:
        if valor is None:
            raise ValueError("Omita o campo para preservar o valor atual; null não é permitido.")
        return valor

    @field_validator("titulo")
    @classmethod
    def validar_titulo(cls, titulo: str) -> str:
        return LivroCadastro.validar_titulo(titulo)

    @field_validator("autores")
    @classmethod
    def preparar_autores(cls, autores: list[str]) -> list[str]:
        return LivroCadastro.preparar_autores(autores)


class LivroConsulta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    titulo: str
    capa_url: str | None = None
    autores: list[AutorLivroConsulta]
    generos: list[GeneroConsulta]
    status: StatusLeitura
    avaliacao: Decimal | None = None

    @field_serializer("avaliacao", when_used="json")
    def serializar_avaliacao(self, valor: Decimal | None) -> float | None:
        return float(valor) if valor is not None else None


Nota = Annotated[Decimal, Field(ge=Decimal("0.5"), le=Decimal("5"), multiple_of=Decimal("0.5"), allow_inf_nan=False)]


class LivroAvaliacaoAlteracao(BaseModel):
    model_config = ConfigDict(extra="forbid")

    avaliacao: Nota | None = Field(description="Nota de 0,5 a 5, em passos de 0,5; null remove a avaliação.")

    @field_validator("avaliacao")
    @classmethod
    def conferir_nota_exata(cls, valor: Decimal | None) -> Decimal | None:
        if valor is not None and valor not in {Decimal(i) / 2 for i in range(1, 11)}:
            raise ValueError("Escolha uma nota de 0,5 a 5, em passos de 0,5.")
        return valor


class BibliotecaConsulta(BaseModel):
    mensagem: str
    livros: list[LivroConsulta]


class LivroCadastrado(BaseModel):
    mensagem: str
    livro: LivroConsulta
    autores_reutilizados: list[AutorConsulta]
