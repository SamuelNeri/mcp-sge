import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from dotenv import dotenv_values

import instalar
from empacotar import gerar_kit


class TestInstalador(unittest.TestCase):
    def test_pastas_de_dados_e_python_em_cada_sistema(self):
        perfil = Path.cwd() / "Perfil de teste"
        dados = perfil / "Dados alternativos"
        ambiente = perfil / ".venv"
        casos = (
            ("win32", {"LOCALAPPDATA": str(dados)}, dados, "Scripts/python.exe"),
            ("linux", {"XDG_DATA_HOME": str(dados)}, dados, "bin/python"),
            ("linux", {"XDG_DATA_HOME": "relativo"}, perfil / ".local/share", "bin/python"),
            ("darwin", {}, perfil / "Library/Application Support", "bin/python"),
        )
        for plataforma, variaveis, dados_esperados, python_relativo in casos:
            with (
                self.subTest(plataforma=plataforma, variaveis=variaveis),
                patch.object(instalar.sys, "platform", plataforma),
                patch.object(instalar.Path, "home", return_value=perfil),
                patch.dict(instalar.os.environ, variaveis, clear=True),
            ):
                self.assertEqual(instalar.pasta_dados_usuario(), dados_esperados)
                self.assertEqual(instalar.python_do_ambiente(ambiente), ambiente / python_relativo)

    def test_registro_preserva_configuracao_e_isola_token(self):
        with tempfile.TemporaryDirectory() as temporario:
            raiz = Path(temporario)
            projeto = raiz / "Projeto do cliente"
            projeto.mkdir()
            dados = raiz / "Dados do cliente"
            config = projeto / ".mcp.json"
            servidor_existente = {"command": "outro-servidor"}
            config.write_text(json.dumps({"mcpServers": {"existente": servidor_existente}}), encoding="utf-8")
            python = instalar.python_do_ambiente(dados / ".venv")
            cnpj = "00000000000100"
            token = "token-test:'\\${literal}#final"

            with (
                patch.object(instalar, "instalar_runtime", return_value=python),
                patch.object(instalar, "diagnosticar", return_value=0) as diagnosticar,
                patch("builtins.print"),
            ):
                self.assertEqual(instalar.instalar(projeto, "1", cnpj, token, dados), 0)

            servidores = json.loads(config.read_text(encoding="utf-8"))["mcpServers"]
            self.assertEqual(servidores["existente"], servidor_existente)
            entrada = servidores[f"sge{cnpj}"]
            credenciais = Path(entrada["args"][-1])
            self.assertTrue(credenciais.is_relative_to(dados))
            self.assertNotIn(token, config.read_text(encoding="utf-8"))
            self.assertEqual(dotenv_values(credenciais, interpolate=False)["SGE_API_TOKEN"], token)
            diagnosticar.assert_called_once_with(python, entrada)

    def test_kit_inclui_os_tres_instaladores_e_modelo_vazio(self):
        with tempfile.TemporaryDirectory() as temporario:
            destino = Path(temporario) / "Kit.zip"
            gerar_kit(destino)
            with ZipFile(destino) as kit:
                self.assertIsNone(kit.testzip())
                self.assertIn("MCP-SGE/Instalar-MCP-SGE.cmd", kit.namelist())
                for extensao in ("sh", "command"):
                    item = kit.getinfo(f"MCP-SGE/Instalar-MCP-SGE.{extensao}")
                    self.assertEqual((item.external_attr >> 16) & 0o777, 0o755)
                    self.assertNotIn(b"\r", kit.read(item))
                self.assertEqual(kit.read("MCP-SGE/.env.sge.example"), b"SGE_CNPJ=\nSGE_API_TOKEN=\n")
                self.assertNotIn("MCP-SGE/.env.sge", kit.namelist())
