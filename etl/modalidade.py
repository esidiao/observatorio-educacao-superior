"""
Modalidade de oferta no Censo da Educação Superior — um lugar só para o código.

Até 2024, TP_MODALIDADE_ENSINO era a modalidade do curso: 1 = presencial,
2 = a distância. A partir do Censo 2025 é o FORMATO DE OFERTA do Decreto
12.456/2025, com uma categoria nova: 3 = semipresencial. Em 2016–2024 só
existiram os códigos 1 e 2 (conferido em cada edição usada aqui).

Duas maneiras de errar em silêncio, e as duas foram evitadas:
  · tratar o 3 como EaD — infla a EaD com cursos que têm carga presencial;
  · filtrar só 1 e 2 — as vagas semipresenciais simplesmente somem do total.

Por isso todo script que separa modalidades chama `conferir()` antes: código
desconhecido aborta, em vez de virar uma linha que nenhum filtro pega.

O semipresencial segue a estrutura da EaD no layout legado (ver
etl/censo2025_adaptador.py): a linha de SEDE não tem UF e carrega as vagas,
atribuídas à UF da mantenedora; as linhas de POLO têm UF e carregam alunos.

Comparabilidade. A categoria não existia antes de 2025: parte do que era
"presencial" ou "a distância" em 2024 é "semipresencial" em 2025. Os campos de
semipresencial só existem a partir de ANO_SEMIPRESENCIAL — num ano anterior o
campo fica AUSENTE, nunca zero, porque zero diria "existia e não houve oferta".
"""
import sys

# SITUAÇÃO DO CURSO (TP_SITUACAO), outra novidade da edição 2025:
# 1 = em atividade, 2 = extinto, 3 = em extinção. Muito curso a distância que o
# Decreto 12.456/2025 encerrou continua no arquivo, com as vagas declaradas — e
# somá-las publicaria expansão da EaD no ano em que ela acabou. Regra da família
# de observatórios:
#   · CAPACIDADE (vagas, cursos, instituições com vaga, concentração) conta só o
#     que está em atividade; o resto sai em campo próprio (vagas_em_extincao);
#   · PESSOAS (matrículas, ingressantes, concluintes, perfil) não se filtram:
#     quem está matriculado existe e tem direito a concluir.
SITUACOES = {"1", "2", "3"}
SITUACAO_ATIVIDADE = "1"
ANO_SITUACAO = 2025
# Colunas de capacidade que deixam de contar quando o curso não está em atividade.
CAPACIDADE = ("QT_VG_TOTAL", "QT_VG_TOTAL_DIURNO", "QT_VG_TOTAL_NOTURNO", "QT_CURSO")

MOD_PRESENCIAL, MOD_EAD, MOD_SEMI = "1", "2", "3"
CONHECIDAS = {MOD_PRESENCIAL, MOD_EAD, MOD_SEMI}
ANO_SEMIPRESENCIAL = 2025


def tem_semipresencial(ano):
    """A edição do Censo já classifica oferta semipresencial?"""
    return int(ano) >= ANO_SEMIPRESENCIAL


def conferir(df, ano):
    """Aborta se aparecer modalidade que este ETL não sabe classificar."""
    presentes = set(df["TP_MODALIDADE_ENSINO"].dropna())
    desconhecidas = presentes - CONHECIDAS
    if desconhecidas:
        sys.exit(f"[ABORTADO] TP_MODALIDADE_ENSINO com código(s) {sorted(desconhecidas)} "
                 f"que o ETL não conhece (esperado: {sorted(CONHECIDAS)}). Reveja o "
                 f"dicionário do Censo antes de publicar.")
    if MOD_SEMI in presentes and not tem_semipresencial(ano):
        sys.exit(f"[ABORTADO] Censo {ano} tem modalidade 3 (semipresencial), que só "
                 f"existe a partir de {ANO_SEMIPRESENCIAL}. O arquivo é mesmo desse ano?")


def aplicar_situacao(df, ano):
    """Marca ATIVO e tira da capacidade o que não está em atividade.

    Altera `df` no lugar e o devolve. As colunas de CAPACIDADE das linhas não
    ativas vão a zero, e o que saiu fica em VG_EXTINCAO e CURSOS_EXTINCAO — assim
    toda soma de capacidade já nasce certa, e ninguém precisa lembrar do filtro.
    As contagens de pessoas não são tocadas. Antes de 2025 o Censo não informava
    a situação: tudo conta como em atividade.
    """
    if int(ano) < ANO_SITUACAO:
        df["ATIVO"] = True
    else:
        if "TP_SITUACAO" not in df.columns:
            sys.exit(f"[ABORTADO] Censo {ano} sem a coluna TP_SITUACAO: sem ela, vaga "
                     f"de curso extinto contaria como capacidade.")
        valores = set(df["TP_SITUACAO"].dropna())
        if valores - SITUACOES or df["TP_SITUACAO"].isna().any():
            sys.exit(f"[ABORTADO] TP_SITUACAO vazio ou com código desconhecido "
                     f"{sorted(valores - SITUACOES)} (esperado: {sorted(SITUACOES)}).")
        df["ATIVO"] = (df["TP_SITUACAO"] == SITUACAO_ATIVIDADE).astype(bool)
    for origem, destino in (("QT_VG_TOTAL", "VG_EXTINCAO"), ("QT_CURSO", "CURSOS_EXTINCAO")):
        if origem in df.columns:
            df[destino] = df[origem].where(~df["ATIVO"], 0)
    for coluna in CAPACIDADE:
        if coluna in df.columns:
            df[coluna] = df[coluna].where(df["ATIVO"], 0)
    return df
