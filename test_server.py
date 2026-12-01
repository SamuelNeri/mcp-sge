import base64
import sys
import unittest
from datetime import datetime
from pathlib import Path

import httpx
from mcp import Client, StdioServerParameters

from server import ApiSge, criar_mcp


PERIODO = {"periodo_inicial": "2026-11-01", "periodo_final": "2026-11-30"}
QUERY_PERIODO = {"PeriodoInicial": "2026-11-01", "PeriodoFinal": "2026-11-30"}
DATAS = {
    "vencimento_inicial": "2026-11-01",
    "vencimento_final": "2026-11-30",
    "pagamento_inicial": "2026-11-02",
    "pagamento_final": "2026-11-29",
}
QUERY_DATAS = {
    "VencimentoInicial": "2026-11-01",
    "VencimentoFinal": "2026-11-30",
    "PagamentoInicial": "2026-11-02",
    "PagamentoFinal": "2026-11-29",
}
RESPONSAVEL = {"cpf_responsavel": "123.456.789-00"}
ALUNO_VINCULADO = {**RESPONSAVEL, "codigo_aluno": 42}
ROTAS = [
    ("sge_listar_alunos_por_responsavel", RESPONSAVEL, "/api/emp/aluno/cpf-resp/12345678900", {}),
    ("sge_consultar_aluno_por_responsavel", ALUNO_VINCULADO, "/api/emp/aluno/cpf-resp/12345678900/42", {}),
    (
        "sge_consultar_parcelas_por_responsavel",
        {**ALUNO_VINCULADO, **DATAS, "pago": True},
        "/api/emp/aluno/cpf-resp/12345678900/42/parcelas",
        {**QUERY_DATAS, "Pago": "true"},
    ),
    ("sge_listar_vendas_por_periodo", PERIODO, "/api/emp/venda/listar-vendas-por-periodo", QUERY_PERIODO),
    (
        "sge_consultar_contas_a_pagar",
        {**DATAS, "situacao_pagamento": 0, "projeto": "007-A", "codigo_forma_pagamento": 2, "codigo_fornecedor": 9},
        "/api/emp/financeiro/contas-a-pagar",
        {**QUERY_DATAS, "SituacaoPagamento": "0", "Projeto": "007-A", "CodigoFormaPagamento": "2", "CodigoFornecedor": "9"},
    ),
    (
        "sge_consultar_contas_a_receber",
        {**DATAS, "situacao_recebimento": 2},
        "/api/emp/financeiro/contas-a-receber",
        {**QUERY_DATAS, "SituacaoRecebimento": "2"},
    ),
    (
        "sge_consultar_fluxo_de_caixa",
        {
            **PERIODO,
            "contas": [1, 2],
            "exibir_fluxo_pendente": False,
            "considerar_dias_uteis_no_vencimento": True,
            "percentual_deducao_simulacao": "0.00000025",
        },
        "/api/emp/financeiro/fluxo-de-caixa",
        {
            **QUERY_PERIODO,
            "Contas": ["1", "2"],
            "ExibirFluxoPendente": "false",
            "ConsiderarDiasUteisNoVencimento": "true",
            "PercentualDeducaoSimulacao": "0.00000025",
        },
    ),
    (
        "sge_consultar_cobranca",
        {"vencimento_inicial": "2026-11-01", "vencimento_final": "2026-11-30"},
        "/api/emp/financeiro/cobranca",
        {"VencimentoInicial": "2026-11-01", "VencimentoFinal": "2026-11-30"},
    ),
    ("sge_listar_adesoes_por_periodo", PERIODO, "/api/emp/adesao/listar-por-periodo", QUERY_PERIODO),
    ("sge_listar_contas", {}, "/api/emp/conta/listagem-simplificada", {}),
]


class TestMcpSge(unittest.IsolatedAsyncioTestCase):
    async def test_diagnostico_isola_credenciais_e_omite_dados(self):
        recebidas = []

        def responder(requisicao):
            recebidas.append(requisicao.headers["Authorization"])
            self.assertEqual(str(requisicao.url), "https://e-api.sge.com.br/api/emp/aluno/00000000000")
            self.assertEqual(requisicao.method, "GET")
            return httpx.Response(200, json={"Nome": "Aluno fictício"})

        empresas = [("00.000.000/0001-00", "token:local"), ("00000000000200", "outro-token")]
        for cnpj, token in empresas:
            api = ApiSge({"SGE_CNPJ": cnpj, "SGE_API_TOKEN": token}, transporte=httpx.MockTransport(responder))
            async with Client(criar_mcp(api)) as cliente:
                resultado = await cliente.call_tool("sge_diagnosticar_conexao", {})
                self.assertFalse(resultado.is_error)
                self.assertTrue(resultado.structured_content["ok"])
                self.assertIsNone(resultado.structured_content["dados"])
                self.assertNotIn("Aluno fictício", str(resultado.content))

        decodificadas = [base64.b64decode(valor.removeprefix("Basic ")).decode() for valor in recebidas]
        self.assertEqual(decodificadas, ["00000000000100:token:local", "00000000000200:outro-token"])

    async def test_consulta_parcelas_encaminha_filtros_e_preserva_401(self):
        def responder(requisicao):
            self.assertEqual(requisicao.url.path, "/api/emp/aluno/12345678900/parcelas")
            self.assertEqual(dict(requisicao.url.params), {"VencimentoInicial": "2026-12-01", "Pago": "false"})
            return httpx.Response(401, json={"Message": "corpo retornado pelo serviço"})

        api = ApiSge(
            {"SGE_CNPJ": "00000000000100", "SGE_API_TOKEN": "token-local"},
            transporte=httpx.MockTransport(responder),
        )
        async with Client(criar_mcp(api)) as cliente:
            resultado = await cliente.call_tool(
                "sge_consultar_parcelas", {"cpf": "123.456.789-00", "vencimento_inicial": "2026-12-01", "pago": False}
            )
            self.assertFalse(resultado.is_error)
            self.assertFalse(resultado.structured_content["ok"])
            self.assertEqual(resultado.structured_content["status_http"], 401)
            self.assertIsNotNone(datetime.fromisoformat(resultado.structured_content["horario_utc"]).tzinfo)
            self.assertNotIn("corpo retornado pelo serviço", str(resultado.content))

    async def test_consulta_aluno_valida_cpf_e_retorna_dados(self):
        caminhos = []

        def responder(requisicao):
            caminhos.append(requisicao.url.path)
            return httpx.Response(200, json={"Nome": "Aluno fictício", "Codigo": 1})

        api = ApiSge(
            {"SGE_CNPJ": "00000000000100", "SGE_API_TOKEN": "token-local"},
            transporte=httpx.MockTransport(responder),
        )
        async with Client(criar_mcp(api)) as cliente:
            invalido = await cliente.call_tool("sge_consultar_aluno", {"cpf": "123/parcelas"})
            self.assertFalse(invalido.structured_content["ok"])
            valido = await cliente.call_tool("sge_consultar_aluno", {"cpf": "123.456.789-00"})
            self.assertTrue(valido.structured_content["ok"])
            self.assertEqual(valido.structured_content["dados"], {"Nome": "Aluno fictício", "Codigo": 1})
        self.assertEqual(caminhos, ["/api/emp/aluno/12345678900"])

    async def test_novas_rotas_e_filtros_da_api(self):
        requisicoes = []

        def responder(requisicao):
            requisicoes.append(requisicao)
            return httpx.Response(200, json=[])

        api = ApiSge(
            {"SGE_CNPJ": "00000000000100", "SGE_API_TOKEN": "token-local"},
            transporte=httpx.MockTransport(responder),
        )
        async with Client(criar_mcp(api)) as cliente:
            for nome, argumentos, rota, parametros in ROTAS:
                with self.subTest(ferramenta=nome):
                    requisicoes.clear()
                    resultado = await cliente.call_tool(nome, argumentos)
                    self.assertFalse(resultado.is_error, resultado.content)
                    self.assertTrue(resultado.structured_content["ok"])
                    self.assertEqual(resultado.structured_content["dados"], [])
                    self.assertEqual(len(requisicoes), 1)
                    requisicao = requisicoes[0]
                    self.assertEqual(requisicao.method, "GET")
                    self.assertEqual(requisicao.url.host, "e-api.sge.com.br")
                    self.assertEqual(requisicao.url.path, rota)
                    self.assertCountEqual(requisicao.url.params.multi_items(), httpx.QueryParams(parametros).multi_items())

    async def test_parametros_obrigatorios_e_intervalos_invertidos(self):
        def responder(requisicao):
            self.fail(f"Não deveria ter enviado a requisição para {requisicao.url.path}")

        api = ApiSge(
            {"SGE_CNPJ": "00000000000100", "SGE_API_TOKEN": "token-local"},
            transporte=httpx.MockTransport(responder),
        )
        async with Client(criar_mcp(api)) as cliente:
            sem_contas = await cliente.call_tool("sge_consultar_fluxo_de_caixa", PERIODO)
            self.assertTrue(sem_contas.is_error)
            invertido = await cliente.call_tool(
                "sge_consultar_cobranca", {"vencimento_inicial": "2026-11-30", "vencimento_final": "2026-11-01"}
            )
            self.assertFalse(invertido.structured_content["ok"])
            self.assertIsNone(invertido.structured_content["status_http"])

    async def test_servidor_stdio_em_clientes_atuais_e_legados(self):
        pasta = Path(__file__).resolve().parent
        servidor = StdioServerParameters(
            command=sys.executable,
            args=[str(pasta / "server.py"), "--env-file", str(pasta / ".env.sge.example")],
            env={"SGE_CNPJ": "00000000000100", "SGE_API_TOKEN": ""},
        )
        for modo in ("legacy", "auto"):
            with self.subTest(modo=modo):
                async with Client(servidor, mode=modo) as cliente:
                    ferramentas = await cliente.list_tools()
                    self.assertEqual(
                        {ferramenta.name for ferramenta in ferramentas.tools},
                        {"sge_diagnosticar_conexao", "sge_consultar_aluno", "sge_consultar_parcelas"}
                        | {nome for nome, *_ in ROTAS},
                    )
                    guia = await cliente.read_resource("sge://implantacao")
                    self.assertIn("mcpServers", guia.contents[0].text)
                    diagnostico = await cliente.call_tool("sge_diagnosticar_conexao", {})
                    self.assertFalse(diagnostico.is_error)
                    self.assertFalse(diagnostico.structured_content["ok"])
                    self.assertIsNone(diagnostico.structured_content["status_http"])
                    self.assertIn("SGE_CNPJ", diagnostico.structured_content["mensagem"])
