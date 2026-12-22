"""Baixa os relatórios da Fenabrave listados em seeds/fontes.csv (SPEC, seção 2).

Salva os PDFs em data/pdf/AAAA_MM.pdf e registra cada um em data/coleta.csv.
PDF já registrado não é baixado de novo e mantém a data de coleta original.
"""

import csv
import hashlib
import sys
import time
from datetime import datetime
from pathlib import Path

import requests
import truststore

RAIZ = Path(__file__).resolve().parent.parent
FONTES = RAIZ / "seeds" / "fontes.csv"
PASTA_PDF = RAIZ / "data" / "pdf"
REGISTRO = RAIZ / "data" / "coleta.csv"

COLUNAS = ["ano_ref", "mes_ref", "parcial", "url", "arquivo", "sha256", "coletado_em"]
INTERVALO_S = 2
TIMEOUT_S = 60
TENTATIVAS = 3


class ErroColeta(Exception):
    """Falha que impede a coleta de continuar."""


def ler_csv(caminho):
    with caminho.open(encoding="utf-8", newline="") as arquivo:
        return list(csv.DictReader(arquivo))


def gravar_registro(linhas):
    """Grava o registro inteiro e só então substitui o anterior."""
    temporario = REGISTRO.with_suffix(".tmp")
    with temporario.open("w", encoding="utf-8", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=COLUNAS, lineterminator="\n")
        escritor.writeheader()
        escritor.writerows(sorted(linhas, key=lambda x: (x["ano_ref"], x["mes_ref"])))
    temporario.replace(REGISTRO)


def validar_pdf(conteudo, origem):
    if not conteudo.startswith(b"%PDF"):
        raise ErroColeta(f"O conteúdo não é um PDF: {origem}")


def baixar(url):
    """Baixa a URL, com novas tentativas só para falhas de rede ou HTTP."""
    for tentativa in range(1, TENTATIVAS + 1):
        try:
            resposta = requests.get(url, timeout=TIMEOUT_S)
            resposta.raise_for_status()
            break
        except requests.RequestException as erro:
            print(f"  tentativa {tentativa} de {TENTATIVAS} falhou: {erro}")
            if tentativa == TENTATIVAS:
                raise ErroColeta(f"Não foi possível baixar {url}") from erro
            time.sleep(INTERVALO_S)
    validar_pdf(resposta.content, url)
    return resposta.content


def agora():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def coletar():
    PASTA_PDF.mkdir(parents=True, exist_ok=True)
    registro = {}
    if REGISTRO.exists():
        registro = {(x["ano_ref"], x["mes_ref"]): x for x in ler_csv(REGISTRO)}

    houve_download = False
    for fonte in ler_csv(FONTES):
        chave = (fonte["ano_ref"], fonte["mes_ref"])
        destino = PASTA_PDF / f"{fonte['ano_ref']}_{int(fonte['mes_ref']):02d}.pdf"
        anterior = registro.get(chave)

        if destino.exists():
            conteudo = destino.read_bytes()
            validar_pdf(conteudo, destino)
            sha256 = hashlib.sha256(conteudo).hexdigest()
            if anterior:
                if anterior["sha256"] != sha256 or anterior["url"] != fonte["url"]:
                    raise ErroColeta(
                        f"{destino.name} não corresponde ao registro em {REGISTRO.name} "
                        "(hash ou URL diferente). Confira antes de apagar o PDF."
                    )
                print(f"{destino.name}: já coletado em {anterior['coletado_em']}")
                continue
            # Sem registro, a data de gravação do arquivo é a melhor evidência da coleta.
            coletado_em = (
                datetime.fromtimestamp(destino.stat().st_mtime)
                .astimezone()
                .isoformat(timespec="seconds")
            )
            print(f"{destino.name}: já existia sem registro; usada a data do arquivo")
        else:
            if houve_download:
                time.sleep(INTERVALO_S)
            print(f"{destino.name}: baixando")
            conteudo = baixar(fonte["url"])
            houve_download = True
            sha256 = hashlib.sha256(conteudo).hexdigest()
            if anterior and anterior["sha256"] != sha256:
                print("  atenção: o PDF publicado mudou desde a última coleta")
            temporario = destino.with_suffix(".tmp")
            temporario.write_bytes(conteudo)
            temporario.replace(destino)
            coletado_em = agora()

        registro[chave] = {
            **fonte,
            "arquivo": destino.relative_to(RAIZ).as_posix(),
            "sha256": sha256,
            "coletado_em": coletado_em,
        }
        gravar_registro(registro.values())

    print(f"Concluído: {len(registro)} relatórios registrados em data/coleta.csv")


if __name__ == "__main__":
    # O terminal do Windows pode não usar UTF-8 por padrão.
    sys.stdout.reconfigure(encoding="utf-8")
    truststore.inject_into_ssl()
    try:
        coletar()
    except ErroColeta as erro:
        sys.exit(f"ERRO: {erro}")
