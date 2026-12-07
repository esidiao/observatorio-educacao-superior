"""
Leitura enxuta do cadastro de cursos do Censo (layout legado).

O arquivo tem 720 mil linhas em 2024 e 935 mil em 2025 (reconstruído por
etl/censo2025_adaptador.py). Lido de uma vez com dtype=str, cada célula vira um
objeto Python: ~1,2 GB só para as ~30 colunas que o ETL usa, mais o buffer de
`low_memory=False` — e numa máquina de 8 GB o pandas parou com
"C error: out of memory" no meio da regressão do Censo 2024.

Aqui o arquivo é lido em blocos; texto vira `category` (um código por célula e
cada valor distinto guardado uma vez) e contagem vira inteiro já no bloco.
Os valores não mudam — "1" continua "1", nulo continua nulo — e a prova é a
regressão: os scripts que passaram a usar este leitor reproduzem os números já
publicados do Censo 2024 sem nenhuma divergência.

No pandas 3, groupby sobre `category` já só devolve os grupos observados
(observed=True), então um curso sem linha num recorte não aparece como grupo
vazio.
"""
import pandas as pd
from pandas.api.types import union_categoricals

BLOCO = 200_000


def ler_censo(caminho, colunas, opcionais=("TP_SITUACAO",)):
    """Lê `colunas` do CSV legado: QT_* como inteiro (vazio → 0), resto como category.

    `opcionais` entram quando existem no arquivo — TP_SITUACAO só existe a partir
    de 2025 (ver etl/modalidade.py).
    """
    cabecalho = pd.read_csv(caminho, sep=";", encoding="latin-1", nrows=0).columns
    faltam = [c for c in colunas if c not in cabecalho]
    if faltam:
        raise ValueError(f"{caminho}: colunas ausentes {faltam}")
    colunas = list(colunas) + [c for c in opcionais if c in cabecalho and c not in colunas]
    qts = [c for c in colunas if c.startswith("QT_")]
    textos = [c for c in colunas if c not in qts]
    partes = []
    for bloco in pd.read_csv(caminho, sep=";", encoding="latin-1", dtype=str,
                             usecols=colunas, chunksize=BLOCO):
        for c in qts:
            bloco[c] = pd.to_numeric(bloco[c], errors="coerce").fillna(0).astype("int64")
        for c in textos:
            bloco[c] = bloco[c].astype("category")
        partes.append(bloco)
    if not partes:
        return pd.DataFrame(columns=colunas)
    # Categorias diferem entre blocos: unir antes de concatenar, senão o concat
    # devolveria texto comum e a economia de memória se perderia. Em ordem
    # alfabética: o groupby itera na ordem das categorias, e só assim ele anda na
    # mesma ordem que andava sobre texto — sem isso, empates em listas ordenadas
    # e a ordem das chaves nos JSON mudavam sem nenhum número mudar.
    saida = {}
    for c in partes[0].columns:
        if c in textos:
            saida[c] = pd.Series(union_categoricals([p[c] for p in partes],
                                                    sort_categories=True), copy=False)
        else:
            saida[c] = pd.concat([p[c] for p in partes], ignore_index=True)
    return pd.DataFrame(saida)[colunas]
