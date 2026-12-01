"""Instala o MCP do SGE em um projeto no Windows, Linux ou macOS."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import warnings
from getpass import GetPassWarning, getpass
from pathlib import Path
from typing import Any


KIT = Path(__file__).resolve().parent
CONFIGURACOES = {"1": Path(".mcp.json"), "2": Path(".cursor/mcp.json")}


def pasta_dados_usuario() -> Path:
    perfil = Path.home()
    if sys.platform == "win32":
        caminho = Path(os.environ.get("LOCALAPPDATA", ""))
        return caminho if caminho.is_absolute() else perfil / "AppData" / "Local"
    if sys.platform == "darwin":
        return perfil / "Library" / "Application Support"
    caminho = Path(os.environ.get("XDG_DATA_HOME", ""))
    return caminho if caminho.is_absolute() else perfil / ".local" / "share"


def python_do_ambiente(ambiente: Path) -> Path:
    if sys.platform == "win32":
        return ambiente / "Scripts" / "python.exe"
    return ambiente / "bin" / "python"


def gravar_arquivo(destino: Path, texto: str) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destino.parent, delete=False) as arquivo:
            temporario = Path(arquivo.name)
            arquivo.write(texto)
        temporario.replace(destino)
    finally:
        if temporario is not None:
            temporario.unlink(missing_ok=True)


def gravar_json(destino: Path, configuracao: dict[str, Any]) -> None:
    gravar_arquivo(destino, json.dumps(configuracao, ensure_ascii=False, indent=2) + "\n")


def registrar_servidor(destino: Path, nome: str, entrada: dict[str, Any]) -> None:
    try:
        configuracao = json.loads(destino.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        configuracao = {}
    except ValueError as erro:
        raise ValueError("a configuração existente não pôde ser lida como JSON") from erro

    if not isinstance(configuracao, dict):
        raise ValueError("a configuração existente precisa ser um objeto JSON")
    servidores = configuracao.setdefault("mcpServers", {})
    if not isinstance(servidores, dict):
        raise ValueError("o campo mcpServers existente precisa ser um objeto JSON")

    if nome in servidores:
        atual = servidores[nome]
        if isinstance(atual, dict) and all(atual.get(campo) == entrada[campo] for campo in ("command", "args")):
            return
        raise ValueError(f"o nome {nome} já está em uso na configuração existente")

    servidores[nome] = entrada
    gravar_json(destino, configuracao)


def instalar_runtime(pasta: Path) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    ambiente = pasta / ".venv"
    python = python_do_ambiente(ambiente)
    if not python.is_file():
        subprocess.run([sys.executable, "-m", "venv", str(ambiente)], check=True)
    subprocess.run(
        [str(python), "-m", "pip", "--disable-pip-version-check", "install", "-r", str(KIT / "requirements.txt")],
        check=True,
    )
    for nome in ("server.py", "README.md"):
        gravar_arquivo(pasta / nome, (KIT / nome).read_text(encoding="utf-8"))
    return python


def diagnosticar(python: Path, entrada: dict[str, Any]) -> int:
    return subprocess.run([str(python), *entrada["args"], "--diagnostico"]).returncode


def instalar(projeto: Path, cliente: str, cnpj: str, token: str, dados_locais: Path) -> int:
    identificador = hashlib.sha256(os.path.normcase(str(projeto)).encode("utf-8")).hexdigest()[:16]
    pasta = dados_locais / "SGE-MCP" / identificador / cnpj
    python = instalar_runtime(pasta)
    credenciais = pasta / ".env.sge"
    token_escapado = token.replace("\\", "\\\\").replace("'", "\\'")
    gravar_arquivo(credenciais, f"SGE_CNPJ={cnpj}\nSGE_API_TOKEN='{token_escapado}'\n")

    nome = f"sge{cnpj}"
    entrada = {
        "command": str(python),
        "args": [str(pasta / "server.py"), "--env-file", str(credenciais)],
    }
    if cliente == "1":
        entrada.update({"type": "stdio", "tools": ["*"]})

    registrado = False
    configuracao = CONFIGURACOES.get(cliente)
    if configuracao is not None:
        destino = projeto / configuracao
        try:
            registrar_servidor(destino, nome, entrada)
        except (OSError, ValueError) as erro:
            print(f"Use o arquivo para importação manual. Motivo: {erro}.")
        else:
            registrado = True
            print(f"Servidor {nome} registrado em {destino}.")
            print("Abra a pasta do projeto no editor e use sge_diagnosticar_conexao no chat.")

    if not registrado:
        destino = pasta / "mcp-sge.json"
        gravar_json(destino, {"mcpServers": {nome: entrada}})
        print(f"Configuração para importar no cliente MCP: {destino}")

    print("\nDiagnóstico da API SGE", flush=True)
    return diagnosticar(python, entrada)


def main() -> int:
    if sys.platform not in {"win32", "linux", "darwin"} or sys.version_info < (3, 11):
        print("Este instalador requer Python 3.11 ou superior no Windows, Linux ou macOS.")
        return 1

    print("Instalação do MCP da API SGE")
    try:
        caminho_projeto = input("Caminho completo da pasta do projeto: ").strip()
        if len(caminho_projeto) >= 2 and caminho_projeto[0] in "\"'" and caminho_projeto[0] == caminho_projeto[-1]:
            caminho_projeto = caminho_projeto[1:-1]
        projeto = Path(caminho_projeto).expanduser()
        if not caminho_projeto or not projeto.is_dir():
            print("Informe o caminho de uma pasta existente.")
            return 1
        projeto = projeto.resolve()

        print("1. VS Code com GitHub Copilot\n2. Cursor\n3. Outro cliente MCP (gerar JSON)")
        cliente = input("Escolha o cliente MCP [1]: ").strip() or "1"
        if cliente not in {"1", "2", "3"}:
            print("Escolha uma das opções 1, 2 ou 3.")
            return 1
        cnpj = re.sub(r"[.\-/]", "", input("CNPJ da empresa: ").strip())
        if not re.fullmatch(r"[0-9]{14}", cnpj):
            print("Informe um CNPJ com 14 dígitos.")
            return 1
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            token = getpass("Token de API do SGE (entrada oculta): ")
        if not token.strip() or any(caractere in token for caractere in "\r\n\0"):
            print("Informe o token de API original em uma única linha.")
            return 1
        return instalar(projeto, cliente, cnpj, token, pasta_dados_usuario())
    except GetPassWarning:
        print("Abra o instalador em um terminal para digitar o token com entrada oculta.")
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\nInstalação cancelada.")
        return 1
    except subprocess.CalledProcessError:
        print("Falha ao preparar o Python. Confira a saída acima e o acesso à internet.")
        return 1
    except OSError as erro:
        print(f"Falha de acesso a um arquivo da instalação: {erro}.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
