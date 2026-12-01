# MCP da API SGE

Use o MCP da API SGE para consultar dados de alunos, responsáveis, vendas, finanças, adesões e contas a partir do agente que você usa no projeto. O servidor roda localmente via `stdio` e usa o CNPJ e o token da empresa configurada. Ele oferece os 12 endpoints de consulta (`GET`) publicados no Help da e-api do SGE e uma ferramenta de diagnóstico.

**[Baixar Kit-MCP-SGE.zip](https://github.com/SamuelNeri/mcp-sge/releases/latest/download/Kit-MCP-SGE.zip)** · [Guia rápido](LEIA-ME.txt) · [Versões publicadas](https://github.com/SamuelNeri/mcp-sge/releases)

## Instalação assistida

Baixe o `Kit-MCP-SGE.zip` na seção **Assets** da versão mais recente e extraia o arquivo. Você precisa de [Python 3.11 ou superior](https://www.python.org/downloads/), com suporte a `venv`, acesso à internet para instalar as dependências e um CNPJ com token de API no SGE.

| Sistema | Na pasta `MCP-SGE` extraída | Dados locais do usuário |
| --- | --- | --- |
| Windows | Abra `Instalar-MCP-SGE.cmd` | `%LOCALAPPDATA%\SGE-MCP` |
| Linux | `sh ./Instalar-MCP-SGE.sh` | `$XDG_DATA_HOME/SGE-MCP` ou `~/.local/share/SGE-MCP` |
| macOS | `sh ./Instalar-MCP-SGE.command` | `~/Library/Application Support/SGE-MCP` |

Execute como o usuário que usa o agente. Informe a pasta do seu projeto e escolha o agente local que iniciará o servidor. O instalador cria o ambiente virtual, recebe o token com entrada oculta, registra o MCP e roda o diagnóstico. O token fica no diretório de dados do usuário, fora do projeto.

- No VS Code com GitHub Copilot, o instalador acrescenta o servidor a `.mcp.json` na raiz do projeto. Abra essa pasta em uma sessão local com Copilot selecionado. [Configuração do MCP no VS Code](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)
- No Cursor, o instalador acrescenta o servidor a `.cursor/mcp.json` no projeto. [Configuração do MCP no Cursor](https://cursor.com/docs/mcp)
- A opção **Outro cliente MCP** gera um JSON para clientes com suporte a `stdio`. Se o instalador detectar um conflito no arquivo do projeto, ele gera um JSON separado com a entrada a ser importada e preserva a configuração que encontrou.

Para a primeira chamada no chat do editor, peça **“Use `sge_diagnosticar_conexao` para verificar minha conexão com o SGE.”** Se funcionar, experimente **“Use o MCP do SGE para listar as contas cadastradas.”** A configuração gerada usa caminhos locais. Cada usuário roda o instalador no ambiente em que o agente executa, inclusive quando trabalha em uma máquina remota ou contêiner. O guia também fica disponível no recurso MCP `sge://implantacao`. [Como os agentes do VS Code localizam o servidor](https://code.visualstudio.com/docs/agents/run/manage-mcp-servers)

## Instalação manual

Abra a pasta que contém `server.py` e `requirements.txt`. No Windows, execute no PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env.sge)) { Copy-Item .env.sge.example .env.sge }
```

No Linux e no macOS, execute no terminal.

```sh
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
[ -e .env.sge ] || cp .env.sge.example .env.sge
```

Preencha `.env.sge` com o CNPJ da empresa e o token original cadastrado no SGE. O servidor normaliza o CNPJ e gera o cabeçalho Basic. Mantenha o arquivo de credenciais fora do controle de versão. Para implantar outra empresa, use um arquivo de credenciais e uma entrada MCP próprios para ela.

```dotenv
SGE_CNPJ=CNPJ_DA_EMPRESA
SGE_API_TOKEN='TOKEN_ORIGINAL_DA_EMPRESA'
```

Valide as credenciais no ambiente onde o MCP vai rodar. No Windows, use o PowerShell.

```powershell
.\.venv\Scripts\python.exe .\server.py --env-file .\.env.sge --diagnostico
```

No Linux e no macOS, use o terminal.

```sh
./.venv/bin/python ./server.py --env-file ./.env.sge --diagnostico
```

O diagnóstico chama a consulta de aluno com o CPF de exemplo do SGE e retorna o status HTTP e o horário UTC da tentativa. Ele omite o corpo da resposta e as credenciais. Um `401` indica que a autenticação foi recusada. Se o CNPJ e o token estiverem conferidos, informe ao suporte do SGE o horário UTC da tentativa e peça o motivo da recusa. Compartilhe o status e o horário para obter ajuda, mantendo o token e os dados dos alunos no seu ambiente.

## Registro no cliente MCP

Use transporte `stdio`, informe o executável Python do ambiente virtual e passe os caminhos absolutos de `server.py` e do arquivo de credenciais como argumentos. Este exemplo usa caminhos do Windows e serve para clientes que usam a chave `mcpServers`. No Linux e no macOS, defina `command` com o caminho absoluto de `.venv/bin/python`.

```json
{
  "mcpServers": {
    "sge-empresa": {
      "command": "C:/caminho/APISGE/mcp-sge/.venv/Scripts/python.exe",
      "args": [
        "C:/caminho/APISGE/mcp-sge/server.py",
        "--env-file",
        "C:/caminho/APISGE/mcp-sge/.env.sge"
      ]
    }
  }
}
```

Se o projeto já injeta `SGE_CNPJ` e `SGE_API_TOKEN` no processo, execute `server.py` sem `--env-file`. Ao indicar um arquivo, o servidor lê as duas credenciais desse arquivo.

## Gerar o kit para os clientes

Na pasta do projeto-fonte, rode `python empacotar.py` no Windows ou `python3 empacotar.py` no Linux e no macOS. O comando gera `Kit-MCP-SGE.zip` na pasta superior. Você também pode passar um caminho de destino como argumento. O ZIP inclui os três instaladores, o guia e o servidor, com um modelo vazio de credenciais.

## Ferramentas

O MCP também oferece `sge_diagnosticar_conexao`, que testa a autenticação com o CPF de exemplo.

| Ferramenta | Rota `GET` | Parâmetros |
| --- | --- | --- |
| `sge_consultar_aluno` | `/api/emp/aluno/{cpf}` | `cpf` |
| `sge_consultar_parcelas` | `/api/emp/aluno/{cpf}/parcelas` | `cpf` e filtros de parcelas |
| `sge_listar_alunos_por_responsavel` | `/api/emp/aluno/cpf-resp/{cpfResponsavel}` | `cpf_responsavel` |
| `sge_consultar_aluno_por_responsavel` | `/api/emp/aluno/cpf-resp/{cpfResponsavel}/{codigoAluno}` | `cpf_responsavel`, `codigo_aluno` |
| `sge_consultar_parcelas_por_responsavel` | `/api/emp/aluno/cpf-resp/{cpfResponsavel}/{codigoAluno}/parcelas` | `cpf_responsavel`, `codigo_aluno` e filtros de parcelas |
| `sge_listar_vendas_por_periodo` | `/api/emp/venda/listar-vendas-por-periodo` | `periodo_inicial`, `periodo_final` |
| `sge_consultar_contas_a_pagar` | `/api/emp/financeiro/contas-a-pagar` | Filtros de datas, `situacao_pagamento`, `projeto`, `codigo_forma_pagamento`, `codigo_fornecedor` |
| `sge_consultar_contas_a_receber` | `/api/emp/financeiro/contas-a-receber` | Filtros de datas e `situacao_recebimento` |
| `sge_consultar_fluxo_de_caixa` | `/api/emp/financeiro/fluxo-de-caixa` | Obrigatórios: `contas`, `periodo_inicial`, `periodo_final`. Opcionais: `exibir_fluxo_pendente`, `considerar_dias_uteis_no_vencimento`, `percentual_deducao_simulacao` |
| `sge_consultar_cobranca` | `/api/emp/financeiro/cobranca` | `vencimento_inicial`, `vencimento_final` |
| `sge_listar_adesoes_por_periodo` | `/api/emp/adesao/listar-por-periodo` | `periodo_inicial`, `periodo_final` |
| `sge_listar_contas` | `/api/emp/conta/listagem-simplificada` | Sem parâmetros |

- Informe os CPFs como texto. Para consultar pelo responsável, obtenha o valor de `codigo_aluno` no campo `Codigo` da listagem de alunos vinculados.
- Os filtros de datas são `vencimento_inicial`, `vencimento_final`, `pagamento_inicial` e `pagamento_final`. As consultas de parcelas também aceitam `pago`. Use datas em `AAAA-MM-DD`.
- Para a situação de pagamento ou recebimento, use `0` para todas, `1` para pagas ou recebidas e `2` para em aberto.
- No fluxo de caixa, informe em `contas` uma lista de códigos, como `[1, 2]`, obtidos em `sge_listar_contas`. O MCP envia cada código em uma ocorrência de `Contas` na URL.
- O SGE documenta, para vendas e adesões, início até 90 dias atrás e intervalo de até 90 dias. Para cobrança, a janela é de até 30 dias e a data final pode ser até 15 dias após hoje.

Consulte `ok` e `status_http` no resultado. Uma consulta HTTP bem-sucedida pode retornar `dados: null` quando a resposta vier vazia. O campo `dados` contém o retorno da rota e pode incluir dados pessoais ou financeiros conforme a consulta.

[Documentação da API SGE](https://e-api.sge.com.br/Help) · [Coleção oficial do SGE](https://e-api.sge.com.br/Content/STD.postman_collection.json)
