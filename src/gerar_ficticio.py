"""Gera seeds/estoque_ficticio.csv (SPEC, seção 4).

TODOS OS VALORES SÃO INVENTADOS. Só os nomes dos modelos são reais, escritos como
nos relatórios da Fenabrave. As quantidades são sorteadas, sem relação com o potencial.
"""

import csv
import random
import sys
from pathlib import Path

DESTINO = Path(__file__).resolve().parent.parent / "seeds" / "estoque_ficticio.csv"

SEMENTE = 42
MAX_KITS = 200
MAX_OS_12M = 600

# Listados em 2024 ou 2025. HYUNDAI/CRETA e GM/TRACKER estão no top 15 do cenário
# padrão e ficam fora de propósito, para demonstrar o sinal nao_cadastrado.
LISTADOS_2024_2025 = [
    "FIAT/STRADA",
    "VW/POLO",
    "FIAT/ARGO",
    "HYUNDAI/HB20",
    "GM/ONIX",
    "VW/T CROSS",
    "FIAT/MOBI",
    "VW/SAVEIRO",
    "NISSAN/KICKS",
    "RENAULT/KWID",
    "GM/ONIX PLUS",
    "HONDA/HR-V",
    "JEEP/COMPASS",
    "TOYOTA/COROLLA CROSS",
    "FIAT/TORO",
    "TOYOTA/HILUX",
    "JEEP/RENEGADE",
    "TOYOTA/COROLLA",
    "BYD/SONG",
    "FORD/RANGER",
    "GM/S10",
    "GM/SPIN",
    "VW/TERA",
    "TOYOTA/YARIS HB",
]

# Listados em 2022 ou 2023 e ausentes em 2024 e 2025.
AUSENTES_2024_2025 = [
    "VW/GOL",
    "VW/VOYAGE",
    "RENAULT/SANDERO",
    "RENAULT/LOGAN",
    "FIAT/SIENA",
    "GM/CRUZE SEDAN",
]


def gerar():
    sorteio = random.Random(SEMENTE)
    with DESTINO.open("w", encoding="utf-8", newline="") as arquivo:
        escritor = csv.writer(arquivo, lineterminator="\n")
        escritor.writerow(["modelo", "kits_estoque", "os_12m", "ficticio"])
        for modelo in LISTADOS_2024_2025 + AUSENTES_2024_2025:
            kits = sorteio.randint(0, MAX_KITS)
            os_12m = sorteio.randint(0, MAX_OS_12M)
            escritor.writerow([modelo, kits, os_12m, "true"])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    gerar()
    print("Estoque FICTÍCIO gravado em seeds/estoque_ficticio.csv")
