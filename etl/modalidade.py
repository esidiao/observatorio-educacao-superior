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
