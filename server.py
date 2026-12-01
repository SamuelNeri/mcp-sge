"""Servidor MCP local para consultas à API do SGE."""

import argparse
import asyncio
import os
import re
from collections.abc import Mapping
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal

import httpx
from dotenv import dotenv_values
from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field


URL_SGE = "https://e-api.sge.com.br"
ROTA_ALUNO = "/api/emp/aluno"
ROTA_RESPONSAVEL = f"{ROTA_ALUNO}/cpf-resp"
ROTA_FINANCEIRO = "/api/emp/financeiro"
CPF_EXEMPLO = "00000000000"
PADRAO_CNPJ = re.compile(r"[0-9]{14}|[0-9]{2}\.[0-9]{3}\.[0-9]{3}/[0-9]{4}-[0-9]{2}")
PADRAO_CPF = re.compile(r"[0-9]{11}|[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}")
CONSULTA = ToolAnnotations(read_only_hint=True, open_world_hint=True)
INTERVALOS = (
    ("PeriodoInicial", "PeriodoFinal"),
    ("VencimentoInicial", "VencimentoFinal"),
    ("PagamentoInicial", "PagamentoFinal"),
)
ValorFiltro = date | Decimal | bool | int | str | list[int] | None
MENSAGENS_HTTP = {
    401: "O SGE recusou a autenticação. Confirme o token e seu vínculo com o CNPJ. "
    "Se o erro persistir, informe o horário UTC ao suporte do SGE.",
    403: "O SGE negou o acesso à rota. Confira as permissões com o suporte do SGE.",
    404: "O SGE retornou 404 para a consulta.",
    429: "O SGE limitou o número de requisições. Aguarde antes de tentar novamente.",
}


class Resultado(BaseModel):
    ok: bool
    mensagem: str
    status_http: int | None = None
    horario_utc: str | None = None
    dados: dict[str, Any] | list[Any] | None = None


def normalizar_documento(valor: str, padrao: re.Pattern[str]) -> str | None:
    if padrao.fullmatch(valor.strip()):
        return re.sub(r"[^0-9]", "", valor)
    return None


def montar_parametros(filtros: Mapping[str, ValorFiltro]) -> httpx.QueryParams:
    parametros: dict[str, str | bool | int | list[int]] = {}
    for chave, valor in filtros.items():
        if isinstance(valor, date):
            valor = valor.isoformat()
        elif isinstance(valor, Decimal):
            valor = format(valor, "f")
        if valor is not None:
            parametros[chave] = valor
    return httpx.QueryParams(parametros)


def filtros_de_datas(
    vencimento_inicial: date | None,
    vencimento_final: date | None,
    pagamento_inicial: date | None,
    pagamento_final: date | None,
) -> dict[str, date | None]:
    return {
        "VencimentoInicial": vencimento_inicial,
        "VencimentoFinal": vencimento_final,
        "PagamentoInicial": pagamento_inicial,
        "PagamentoFinal": pagamento_final,
    }


class ApiSge:
    def __init__(
        self,
        config: Mapping[str, str | None],
        *,
        transporte: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.cnpj = normalizar_documento(config.get("SGE_CNPJ") or "", PADRAO_CNPJ)
        self._token = config.get("SGE_API_TOKEN") or ""
        self._transporte = transporte

    async def diagnosticar(self) -> Resultado:
        return await self.consultar(f"{ROTA_ALUNO}/{CPF_EXEMPLO}", diagnostico=True)

    async def consultar(
        self, rota: str, *, filtros: Mapping[str, ValorFiltro] | None = None, diagnostico: bool = False
    ) -> Resultado:
        filtros = filtros or {}
        for chave_inicio, chave_fim in INTERVALOS:
            inicio, fim = filtros.get(chave_inicio), filtros.get(chave_fim)
            if isinstance(inicio, date) and isinstance(fim, date) and inicio > fim:
                return Resultado(ok=False, mensagem="A data inicial deve ser anterior ou igual à data final.")

        if self.cnpj is None:
            return Resultado(ok=False, mensagem="Configure SGE_CNPJ com o CNPJ da empresa.")
        if not self._token.strip():
            return Resultado(ok=False, mensagem="Configure SGE_API_TOKEN com o token de API da empresa.")

        horario = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        try:
            async with httpx.AsyncClient(
                base_url=URL_SGE,
                auth=httpx.BasicAuth(self.cnpj, self._token),
                headers={"Accept": "application/json"},
                timeout=20,
                follow_redirects=False,
                transport=self._transporte,
            ) as cliente:
                resposta = await cliente.get(rota, params=montar_parametros(filtros))
        except httpx.TimeoutException:
            return Resultado(ok=False, mensagem="Tempo de resposta do SGE esgotado.", horario_utc=horario)
        except httpx.RequestError:
            return Resultado(ok=False, mensagem="Falha de conexão com a API do SGE.", horario_utc=horario)

        status = resposta.status_code
        if not resposta.is_success:
            mensagem = MENSAGENS_HTTP.get(status, f"O SGE retornou HTTP {status}.")
            return Resultado(ok=False, mensagem=mensagem, status_http=status, horario_utc=horario)

        try:
            dados = resposta.json() if resposta.content.strip() else None
            if dados is not None and not isinstance(dados, (dict, list)):
                raise ValueError("Esperado objeto, lista ou nulo.")
        except ValueError:
            return Resultado(
                ok=False, mensagem="Resposta inesperada da API do SGE.", status_http=status, horario_utc=horario
            )

        if diagnostico:
            return Resultado(
                ok=True, mensagem="A chamada autenticada ao SGE foi concluída.", status_http=status, horario_utc=horario
            )

        return Resultado(
            ok=True,
            mensagem="Consulta concluída.",
            status_http=status,
            horario_utc=horario,
            dados=dados,
        )


def criar_mcp(api: ApiSge) -> MCPServer:
    mcp = MCPServer(
        "SGE API",
        instructions="Consultas à API do SGE para a empresa configurada. Consulte sge://implantacao para a configuração.",
        log_level="WARNING",
    )

    @mcp.resource("sge://implantacao", mime_type="text/markdown")
    def guia_implantacao() -> str:
        """Guia de configuração do MCP para um projeto cliente."""
        return Path(__file__).with_name("README.md").read_text(encoding="utf-8")

    @mcp.tool(annotations=CONSULTA)
    async def sge_diagnosticar_conexao() -> Resultado:
        """Testa as credenciais configuradas com o CPF de exemplo, exibindo status e horário UTC."""
        return await api.diagnosticar()

    @mcp.tool(annotations=CONSULTA)
    async def sge_consultar_aluno(cpf: str) -> Resultado:
        """Consulta os dados básicos de um aluno pelo CPF, com ou sem pontuação."""
        cpf_normalizado = normalizar_documento(cpf, PADRAO_CPF)
        if cpf_normalizado is None:
            return Resultado(ok=False, mensagem="Informe um CPF com 11 dígitos.")
        return await api.consultar(f"{ROTA_ALUNO}/{cpf_normalizado}")

    @mcp.tool(annotations=CONSULTA)
    async def sge_consultar_parcelas(
        cpf: str,
        vencimento_inicial: date | None = None,
        vencimento_final: date | None = None,
        pagamento_inicial: date | None = None,
        pagamento_final: date | None = None,
        pago: bool | None = None,
    ) -> Resultado:
        """Consulta parcelas pelo CPF. Datas opcionais seguem AAAA-MM-DD. Use pago=true para parcelas pagas."""
        cpf_normalizado = normalizar_documento(cpf, PADRAO_CPF)
        if cpf_normalizado is None:
            return Resultado(ok=False, mensagem="Informe um CPF com 11 dígitos.")

        return await api.consultar(
            f"{ROTA_ALUNO}/{cpf_normalizado}/parcelas",
            filtros={
                **filtros_de_datas(vencimento_inicial, vencimento_final, pagamento_inicial, pagamento_final),
                "Pago": pago,
            },
        )

    @mcp.tool(annotations=CONSULTA)
    async def sge_listar_alunos_por_responsavel(cpf_responsavel: str) -> Resultado:
        """Lista os alunos vinculados ao CPF do pai ou da mãe. O campo Codigo identifica o aluno nas próximas consultas."""
        cpf = normalizar_documento(cpf_responsavel, PADRAO_CPF)
        if cpf is None:
            return Resultado(ok=False, mensagem="Informe um CPF de responsável com 11 dígitos.")
        return await api.consultar(f"{ROTA_RESPONSAVEL}/{cpf}")

    @mcp.tool(annotations=CONSULTA)
    async def sge_consultar_aluno_por_responsavel(cpf_responsavel: str, codigo_aluno: int) -> Resultado:
        """Consulta os dados do aluno pelo CPF do responsável e pelo código retornado na listagem de alunos vinculados."""
        cpf = normalizar_documento(cpf_responsavel, PADRAO_CPF)
        if cpf is None:
            return Resultado(ok=False, mensagem="Informe um CPF de responsável com 11 dígitos.")
        return await api.consultar(f"{ROTA_RESPONSAVEL}/{cpf}/{codigo_aluno}")

    @mcp.tool(annotations=CONSULTA)
    async def sge_consultar_parcelas_por_responsavel(
        cpf_responsavel: str,
        codigo_aluno: int,
        vencimento_inicial: date | None = None,
        vencimento_final: date | None = None,
        pagamento_inicial: date | None = None,
        pagamento_final: date | None = None,
        pago: bool | None = None,
    ) -> Resultado:
        """Consulta parcelas pelo CPF do responsável e código do aluno. As datas opcionais usam AAAA-MM-DD."""
        cpf = normalizar_documento(cpf_responsavel, PADRAO_CPF)
        if cpf is None:
            return Resultado(ok=False, mensagem="Informe um CPF de responsável com 11 dígitos.")
        return await api.consultar(
            f"{ROTA_RESPONSAVEL}/{cpf}/{codigo_aluno}/parcelas",
            filtros={
                **filtros_de_datas(vencimento_inicial, vencimento_final, pagamento_inicial, pagamento_final),
                "Pago": pago,
            },
        )

    @mcp.tool(annotations=CONSULTA)
    async def sge_listar_vendas_por_periodo(
        periodo_inicial: date | None = None, periodo_final: date | None = None
    ) -> Resultado:
        """Lista vendas. Datas em AAAA-MM-DD. O SGE documenta limite de 90 dias retroativos e 90 dias entre as datas."""
        return await api.consultar(
            "/api/emp/venda/listar-vendas-por-periodo",
            filtros={"PeriodoInicial": periodo_inicial, "PeriodoFinal": periodo_final},
        )

    @mcp.tool(annotations=CONSULTA)
    async def sge_consultar_contas_a_pagar(
        vencimento_inicial: date | None = None,
        vencimento_final: date | None = None,
        pagamento_inicial: date | None = None,
        pagamento_final: date | None = None,
        situacao_pagamento: Literal[0, 1, 2] | None = None,
        projeto: str | None = None,
        codigo_forma_pagamento: int | None = None,
        codigo_fornecedor: int | None = None,
    ) -> Resultado:
        """Lista contas a pagar. Situação: 0 para todas, 1 para pagas e 2 para em aberto. Datas em AAAA-MM-DD."""
        return await api.consultar(
            f"{ROTA_FINANCEIRO}/contas-a-pagar",
            filtros={
                **filtros_de_datas(vencimento_inicial, vencimento_final, pagamento_inicial, pagamento_final),
                "SituacaoPagamento": situacao_pagamento,
                "Projeto": projeto,
                "CodigoFormaPagamento": codigo_forma_pagamento,
                "CodigoFornecedor": codigo_fornecedor,
            },
        )

    @mcp.tool(annotations=CONSULTA)
    async def sge_consultar_contas_a_receber(
        vencimento_inicial: date | None = None,
        vencimento_final: date | None = None,
        pagamento_inicial: date | None = None,
        pagamento_final: date | None = None,
        situacao_recebimento: Literal[0, 1, 2] | None = None,
    ) -> Resultado:
        """Lista contas a receber. Situação: 0 para todas, 1 para recebidas e 2 para em aberto. Datas em AAAA-MM-DD."""
        return await api.consultar(
            f"{ROTA_FINANCEIRO}/contas-a-receber",
            filtros={
                **filtros_de_datas(vencimento_inicial, vencimento_final, pagamento_inicial, pagamento_final),
                "SituacaoRecebimento": situacao_recebimento,
            },
        )

    @mcp.tool(annotations=CONSULTA)
    async def sge_consultar_fluxo_de_caixa(
        contas: Annotated[list[int], Field(min_length=1, description="Códigos da listagem de contas do SGE")],
        periodo_inicial: date,
        periodo_final: date,
        exibir_fluxo_pendente: bool | None = None,
        considerar_dias_uteis_no_vencimento: bool | None = None,
        percentual_deducao_simulacao: Decimal | None = None,
    ) -> Resultado:
        """Consulta o fluxo de caixa das contas no período informado. Use datas em AAAA-MM-DD."""
        return await api.consultar(
            f"{ROTA_FINANCEIRO}/fluxo-de-caixa",
            filtros={
                "Contas": contas,
                "PeriodoInicial": periodo_inicial,
                "PeriodoFinal": periodo_final,
                "ExibirFluxoPendente": exibir_fluxo_pendente,
                "ConsiderarDiasUteisNoVencimento": considerar_dias_uteis_no_vencimento,
                "PercentualDeducaoSimulacao": percentual_deducao_simulacao,
            },
        )

    @mcp.tool(annotations=CONSULTA)
    async def sge_consultar_cobranca(
        vencimento_inicial: date | None = None, vencimento_final: date | None = None
    ) -> Resultado:
        """Lista parcelas para cobrança. O SGE documenta janela de até 30 dias e data final até 15 dias após hoje."""
        return await api.consultar(
            f"{ROTA_FINANCEIRO}/cobranca",
            filtros={"VencimentoInicial": vencimento_inicial, "VencimentoFinal": vencimento_final},
        )

    @mcp.tool(annotations=CONSULTA)
    async def sge_listar_adesoes_por_periodo(
        periodo_inicial: date | None = None, periodo_final: date | None = None
    ) -> Resultado:
        """Lista adesões. Datas em AAAA-MM-DD. O SGE documenta limite de 90 dias retroativos e 90 dias entre as datas."""
        return await api.consultar(
            "/api/emp/adesao/listar-por-periodo",
            filtros={"PeriodoInicial": periodo_inicial, "PeriodoFinal": periodo_final},
        )

    @mcp.tool(annotations=CONSULTA)
    async def sge_listar_contas() -> Resultado:
        """Lista os códigos, descrições e situação das contas cadastradas no SGE."""
        return await api.consultar("/api/emp/conta/listagem-simplificada")

    return mcp


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, help="Arquivo de credenciais desta empresa.")
    parser.add_argument("--diagnostico", action="store_true", help="Testa a API e imprime o resultado em JSON.")
    args = parser.parse_args()

    config: Mapping[str, str | None] = os.environ
    if args.env_file is not None:
        try:
            with args.env_file.open(encoding="utf-8-sig") as arquivo:
                config = dotenv_values(stream=arquivo, interpolate=False)
        except (OSError, UnicodeError):
            parser.error("Não foi possível ler --env-file. Use um arquivo de texto UTF-8 acessível.")

    api = ApiSge(config)
    if args.diagnostico:
        resultado = asyncio.run(api.diagnosticar())
        print(resultado.model_dump_json(exclude={"dados"}, exclude_none=True, indent=2))
        return 0 if resultado.ok else 1

    criar_mcp(api).run(transport="stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
