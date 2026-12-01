"""Gera o kit de instalação do MCP SGE para distribuição aos clientes."""

import argparse
import tempfile
from pathlib import Path
from stat import S_IFREG
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


PROJETO = Path(__file__).resolve().parent
ARQUIVOS_DO_KIT = (
    ".env.sge.example",
    ".gitignore",
    "Instalar-MCP-SGE.cmd",
    "Instalar-MCP-SGE.command",
    "Instalar-MCP-SGE.sh",
    "LEIA-ME.txt",
    "README.md",
    "instalar.py",
    "requirements.txt",
    "server.py",
)


def gerar_kit(destino: Path) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destino.parent) as diretorio_temporario:
        arquivo = Path(diretorio_temporario) / destino.name
        with ZipFile(arquivo, "w") as kit:
            for nome in ARQUIVOS_DO_KIT:
                conteudo = (PROJETO / nome).read_bytes().replace(b"\r\n", b"\n")
                if nome.endswith(".cmd"):
                    conteudo = conteudo.replace(b"\n", b"\r\n")

                item = ZipInfo(f"MCP-SGE/{nome}")
                item.create_system = 3
                modo = 0o755 if nome.endswith((".sh", ".command")) else 0o644
                item.external_attr = (S_IFREG | modo) << 16
                kit.writestr(item, conteudo, compress_type=ZIP_DEFLATED, compresslevel=9)
        arquivo.replace(destino)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destino", type=Path, nargs="?", default=PROJETO.parent / "Kit-MCP-SGE.zip")
    args = parser.parse_args()
    gerar_kit(args.destino)
    print(f"Kit MCP SGE gerado em {args.destino.resolve()}")


if __name__ == "__main__":
    main()
