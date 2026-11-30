"""
Vigia do Censo (etl/verificar_novo_censo.py), sem rede.

    python tests/test_vigia_censo.py

Em 2026-11-26 o INEP publicou o Censo 2025 como
microdados_censo_educacao_superior_2025.zip — sem o "da" que o nome teve até
2024. O vigia que só sondava o nome antigo recebia 404 e dizia "nada novo" com
o arquivo no ar. Estes testes falham no código anterior.
"""
import sys
import urllib.error
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "etl"))
import verificar_novo_censo as vigia  # noqa: E402

falhas = []


def checar(cond, msg):
    if not cond:
        falhas.append(msg)


class Resposta:
    headers = {"Content-Length": str(300 * 1048576)}


def servidor(respostas):
    """Simula o INEP: respostas[trecho da URL] = "ok" | 404 | "queda"."""
    @contextmanager
    def abrir(url, timeout=None, metodo=None):
        for trecho, r in respostas.items():
            if trecho in url:
                if r == "ok":
                    yield Resposta()
                    return
                if r == 404:
                    raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
                raise ConnectionError("servidor derrubou a conexão")
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
    return abrir


def com_servidor(respostas, ano=2025):
    original, espera = vigia.abrir, vigia.time.sleep
    vigia.abrir, vigia.time.sleep = servidor(respostas), (lambda *_: None)
    try:
        return vigia.existe(ano)
    finally:
        vigia.abrir, vigia.time.sleep = original, espera


def test_nome_novo_e_detectado():
    publicado, mb = com_servidor({"censo_educacao_superior_2025": "ok",
                                  "censo_da_educacao_superior_2025": 404})
    checar(publicado and mb == 300, "Censo 2025 publicado sob o nome novo não foi detectado")


def test_nome_antigo_continua_valendo():
    publicado, _ = com_servidor({"censo_da_educacao_superior_2025": "ok"})
    checar(publicado, "nome antigo deixou de ser reconhecido")


def test_404_em_todos_os_nomes_e_nao_publicado():
    publicado, _ = com_servidor({})
    checar(publicado is False, "404 em todos os nomes deveria ser 'não publicado'")


def test_queda_num_nome_nao_vira_nada_novo():
    try:
        com_servidor({"censo_da_educacao_superior_2025": 404,
                      "censo_educacao_superior_2025": "queda"})
        checar(False, "404 num nome + queda no outro não pode virar 'não publicado'")
    except RuntimeError:
        pass


def main():
    for t in (test_nome_novo_e_detectado, test_nome_antigo_continua_valendo,
              test_404_em_todos_os_nomes_e_nao_publicado,
              test_queda_num_nome_nao_vira_nada_novo):
        antes = len(falhas)
        t()
        print(f"  [{'OK' if len(falhas) == antes else 'FALHOU'}] {t.__name__}")
    if falhas:
        print(f"\n[FALHOU] {len(falhas)} problema(s):")
        for f in falhas:
            print(f"  - {f}")
        sys.exit(1)
    print("\n[PASSOU] Vigia reconhece os dois nomes do arquivo do Censo.")


if __name__ == "__main__":
    main()
