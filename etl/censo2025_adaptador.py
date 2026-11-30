"""
Censo da Educação Superior 2025 (sete tabelas) → layout legado do ETL.

Uso (este observatório cobre todos os cursos):
    python etl/censo2025_adaptador.py --origem <dir 'dados' do Censo 2025> \
        --saida <dir> --todos

    # um curso só, como no observatório de Farmácia (trecho do rótulo CINE):
    python etl/censo2025_adaptador.py --origem ... --saida ... --rotulo FARMACIA

Gera, em --saida, MICRODADOS_CADASTRO_CURSOS_2025.CSV e
MICRODADOS_ED_SUP_IES_2025.CSV no mesmo layout que o INEP publicou de 2016 a
2024 — o que etl/ingestao.py, serie.py, serie_agregada.py, instituicoes.py,
municipios_ies.py e catalogo.py já leem. Derivado do adaptador do Observatório
da Formação Farmacêutica (PR #18 daquele repositório), com o modo --todos.

Por que traduzir em vez de reescrever o ETL. A partir de 2025 o INEP trocou os
dois arquivos tradicionais por sete tabelas (ies, curso, local_oferta, aluno,
docente, biblioteca, laboratorio), renomeou colunas (QT_VG_TOTAL → QT_VAGA_TOTAL,
QT_MAT → QT_MATRICULA_TOTAL, SG_UF → SG_UF_LO...), tirou da tabela de cursos as
linhas de polo EaD e tirou do cadastro de IES o corpo docente. Reescrever cada
script arriscaria divergir em silêncio da série 2016–2024; traduzir UMA vez e
conferir a tradução deixa um único ponto a auditar.

Como as camadas do layout legado são reconstruídas (conferido no 2024: a sede
EaD tem vagas e nenhuma matrícula; o polo tem matrículas e nenhuma vaga):

    TP_DIMENSAO 1  curso presencial      ← tabela_curso (modalidade 1) + tabela_aluno nível 2
    TP_DIMENSAO 3  sede EaD/semi, sem UF ← tabela_curso (modalidades 2 e 3); só vagas
    TP_DIMENSAO 2  polo (local de oferta) ← tabela_aluno nível 3 (modalidades 2 e 3); só alunos
    TP_DIMENSAO 4  polo sem UF (exterior) ← idem, sem UF

    Cadastro de IES ← tabela_ies + tabela_docente nível 1 (QT_DOC_*, por IES)

Três armadilhas da fonte, todas tratadas e verificadas aqui:

 1. SEPARADOR DE MILHAR DENTRO DA CÉLULA. Em colunas de recorte (QT_ING_FEM,
    QT_DOC_EX_FEMI...) valores ≥ 1000 vêm como "9.731". Lido como número vira
    9,731 e quebra qualquer percentual sem erro nenhum. Conferência: FEM + MASC
    tem de ser igual a QT_ING em toda linha de curso.
 2. SUPRESSÃO. Células com 3 ou menos ocorrências vêm como "-". Ficam vazias
    (NaN), nunca 0. Totais (QT_ING, QT_MAT, QT_CONC) não são suprimidos.
 3. MODALIDADE. Até 2024, TP_MODALIDADE_ENSINO era a modalidade do curso
    (1 = presencial, 2 = EaD). Em 2025 passa a ser o FORMATO DE OFERTA do
    Decreto 12.456/2025, com a categoria nova 3 = Semipresencial. Em 2016–2024
    só existiram os códigos 1 e 2 (conferido em cada Censo). Quem assumir que o
    3 é EaD, ou que é ignorável, perde ou reclassifica vagas em silêncio — por
    isso o código 3 sai daqui intacto, e código desconhecido aborta.
 4. TURNO. Em 2025 o integral saiu do diurno e virou coluna própria; o diurno
    legado é diurno + integral, e diurno + noturno = total é conferido.

Memória (modo --todos). A tabela_aluno tem 815 MB e ~975 mil linhas com mais de
300 colunas. Ela é lida em blocos, só com as colunas que o ETL usa, e os polos
guardam apenas CO_CURSO, município e contagens: o resto (IES, CINE, região...)
vem da tabela de cursos e de uma tabela de municípios na hora de gravar, bloco
a bloco. Os arquivos são gravados com nome provisório e só renomeados depois
que todas as somas conferem.
"""
import argparse
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

try:
    import pandas as pd
except ImportError:
    sys.exit("Instale as dependências: pip install -r requirements.txt")

ARQ = {
    "curso": "ces2025_microdados_tabela_curso.csv",
    "ies": "ces2025_microdados_tabela_ies.csv",
    "aluno": "ces2025_microdados_tabela_aluno.csv",
    "docente": "ces2025_microdados_tabela_docente.csv",
}

MODALIDADES = {"1", "2", "3"}     # presencial, a distância, semipresencial (2025+)

GEO_LEGADO = ["NO_REGIAO", "CO_REGIAO", "NO_UF", "SG_UF", "CO_UF",
              "NO_MUNICIPIO", "CO_MUNICIPIO", "IN_CAPITAL"]
GEO_LO = ["NO_REGIAO_LO", "CO_REGIAO_LO", "NO_UF_LO", "SG_UF_LO", "CO_UF_LO",
          "NO_MUNICIPIO_LO", "CO_MUNICIPIO_LO", "IN_CAPITAL_LO"]
IDENT = ["NU_ANO_CENSO", "TP_ORGANIZACAO_ACADEMICA", "TP_REDE",
         "TP_CATEGORIA_ADMINISTRATIVA", "IN_COMUNITARIA", "IN_CONFESSIONAL",
         "CO_IES", "NO_CURSO", "CO_CURSO", "NO_CINE_ROTULO", "CO_CINE_ROTULO",
         "CO_CINE_AREA_GERAL", "NO_CINE_AREA_GERAL", "CO_CINE_AREA_ESPECIFICA",
         "NO_CINE_AREA_ESPECIFICA", "CO_CINE_AREA_DETALHADA",
         "NO_CINE_AREA_DETALHADA", "TP_GRAU_ACADEMICO", "TP_MODALIDADE_ENSINO",
         "TP_NIVEL_ACADEMICO"]
EXTRA = ["TP_SITUACAO", "IN_GRATUITO"]
# Quantidades da tabela de cursos, com o nome que o ETL conhece.
VAGAS = {"QT_VAGA_TOTAL": "QT_VG_TOTAL",
         "QT_VAGAS_TOTAL_DIURNO": "QT_VG_TOTAL_DIURNO",
         "QT_VAGAS_TOTAL_NOTURNO": "QT_VG_TOTAL_NOTURNO",
         "QT_VAGAS_TOTAL_EAD": "QT_VG_TOTAL_EAD",
         "QT_VAGAS_TOTAL_SEMI_PRES": "QT_VG_TOTAL_SEMI_PRES",
         "QT_INSCRITO_TOTAL": "QT_INSCRITO_TOTAL"}
TOTAIS_CURSO = ["QT_CURSO", "QT_MATRICULA_TOTAL", "QT_CONCLUINTE_TOTAL",
                "QT_INGRESSO_TOTAL"]
# Turno. Em 2024 havia só QT_VG_TOTAL_DIURNO e _NOTURNO, e os dois somavam o
# total em todo curso presencial: o diurno incluía o integral. Em 2025 o INEP
# separou o integral (QT_VAGAS_TOTAL_INTEGRAL) e o DIURNO passou a ser só
# matutino + vespertino — diurno + noturno deixou de fechar em 5.343 dos 34.011
# cursos presenciais. O diurno legado é reconstruído como diurno + integral.
INTEGRAL = "QT_VAGAS_TOTAL_INTEGRAL"

# Contagens de alunos que algum script do ETL lê. No modo --todos só estas
# saem da tabela_aluno: as ~280 colunas restantes multiplicariam a memória por
# vinte sem que nenhum número publicado dependesse delas.
QT_ETL = ["QT_ING", "QT_ING_FEM", "QT_ING_MASC",
          "QT_ING_BRANCA", "QT_ING_PRETA", "QT_ING_PARDA", "QT_ING_AMARELA",
          "QT_ING_INDIGENA", "QT_ING_CORND",
          "QT_ING_FIES", "QT_ING_PROUNII", "QT_ING_PROUNIP",
          "QT_MAT", "QT_CONC"]

# Corpo docente por IES: em 2024 estava no cadastro de IES; em 2025 está na
# tabela_docente, nível de agregação 1 (uma linha por IES). Conferido em 2024:
# QT_DOC_TOTAL == QT_DOC_EXE (em exercício) em todas as 2.561 IES; em 2025
# QT_DOC_TOTAL == FEMI + MASC (em exercício) em todas as 2.550.
DOCENTE = ["QT_DOC_TOTAL", "QT_DOC_EX_FEMI", "QT_DOC_EX_MASC", "QT_DOC_EX_SEM_GRAD",
           "QT_DOC_EX_GRAD", "QT_DOC_EX_ESP", "QT_DOC_EX_MEST", "QT_DOC_EX_DOUT",
           "QT_DOC_EX_INT", "QT_DOC_EX_INT_DE", "QT_DOC_EX_INT_SEM_DE",
           "QT_DOC_EX_PARC", "QT_DOC_EX_HOR"]

BLOCO = 100_000
_MILHAR = re.compile(r"^\d{1,3}(\.\d{3})+$")
_INTEIRO = re.compile(r"^\d+$")


def norm(s):
    s = unicodedata.normalize("NFD", str(s).upper())
    return "".join(c for c in s if unicodedata.category(c) != "Mn").strip()


def contagem(serie, nome=""):
    """
    Converte uma coluna de contagem do INEP em número, sem adivinhar.

    "-"/vazio  → NaN (suprimido ou ausente; JAMAIS 0)
    "9.731"    → 9731 (separador de milhar dentro da célula)
    "928"      → 928
    qualquer outra coisa → ValueError: formato novo não vira número calado.
    """
    s = serie.astype("string").str.strip()
    vazio = s.isna() | s.isin(["-", ""])
    milhar = s.str.fullmatch(_MILHAR.pattern).fillna(False)
    inteiro = s.str.fullmatch(_INTEIRO.pattern).fillna(False)
    estranho = ~(vazio | milhar | inteiro)
    if estranho.any():
        raise ValueError(f"{nome}: formato de contagem desconhecido: "
                         f"{s[estranho].unique()[:5].tolist()}")
    limpo = s.where(~milhar, s.str.replace(".", "", regex=False))
    return pd.to_numeric(limpo.where(~vazio), errors="raise").astype("Int64")


def ler_curso(origem, rotulo=None, todos=False):
    df = pd.read_csv(Path(origem) / ARQ["curso"], sep=";", encoding="utf-8-sig",
                     dtype=str, low_memory=False)
    if not todos:
        alvo = norm(rotulo)
        df = df[df["NO_CINE_ROTULO"].apply(norm).str.contains(alvo, na=False)].copy()
    if df.empty:
        sys.exit(f"[ERRO] Nenhum curso com rótulo CINE contendo '{rotulo}'. Layout mudou?")
    if df["CO_CURSO"].duplicated().any():
        sys.exit("[ERRO] CO_CURSO repetido na tabela de cursos: o adaptador assume "
                 "uma linha por curso (verificado em 2025).")
    desconhecidas = set(df["TP_MODALIDADE_ENSINO"].dropna()) - MODALIDADES
    if desconhecidas or df["TP_MODALIDADE_ENSINO"].isna().any():
        sys.exit(f"[ERRO] TP_MODALIDADE_ENSINO com código(s) {sorted(desconhecidas)} "
                 f"ou vazio: reveja o dicionário do Censo antes de traduzir.")
    for c in list(VAGAS) + TOTAIS_CURSO:
        df[c] = contagem(df[c], c)
    if INTEGRAL in df:
        df["QT_VAGAS_TOTAL_DIURNO"] = (df["QT_VAGAS_TOTAL_DIURNO"]
                                       + contagem(df[INTEGRAL], INTEGRAL).fillna(0))
    return df


def ler_aluno(origem, codigos=None, qts=None, rel=print):
    """
    Lê a tabela_aluno em blocos. Devolve (alunos, municipios):

    alunos     — níveis 2 (curso) e 3 (curso × local de oferta), só com
                 CO_CURSO, nível, modalidade, UF/município do local e contagens;
    municipios — CO_MUNICIPIO_LO → colunas geográficas do local, para remontar
                 o layout na gravação sem carregar 8 textos por polo.
    """
    caminho = Path(origem) / ARQ["aluno"]
    cabecalho = pd.read_csv(caminho, sep=";", encoding="utf-8-sig", nrows=0).columns
    todas_qt = [c for c in cabecalho
                if c.startswith(("QT_ING", "QT_MAT", "QT_CONC", "QT_ALUNO", "QT_SIT"))]
    qts = todas_qt if qts is None else list(qts)
    faltam = set(qts) - set(cabecalho)
    if faltam:
        sys.exit(f"[ERRO] tabela_aluno sem as colunas {sorted(faltam)}. Layout mudou?")
    chave = ["TP_NIVEL_AGREGACAO", "CO_CURSO", "TP_MODALIDADE_ENSINO"]
    partes, geo = [], []
    lidas = 0
    for bloco in pd.read_csv(caminho, sep=";", encoding="utf-8-sig", dtype=str,
                             chunksize=BLOCO, usecols=chave + GEO_LO + qts):
        lidas += len(bloco)
        bloco = bloco[bloco["TP_NIVEL_AGREGACAO"].isin(["2", "3"])]
        if codigos is not None:
            bloco = bloco[bloco["CO_CURSO"].isin(codigos)]
        if bloco.empty:
            continue
        geo.append(bloco[GEO_LO].dropna(subset=["CO_MUNICIPIO_LO"]).drop_duplicates())
        enxuto = bloco[chave + ["SG_UF_LO", "CO_MUNICIPIO_LO"]].copy()
        for c in qts:
            enxuto[c] = contagem(bloco[c], c)
        partes.append(enxuto)
    if not partes:
        sys.exit("[ERRO] tabela_aluno vazia para os cursos selecionados.")
    alunos = pd.concat(partes, ignore_index=True)
    for c in ("TP_NIVEL_AGREGACAO", "TP_MODALIDADE_ENSINO", "SG_UF_LO"):
        alunos[c] = alunos[c].astype("category")
    municipios = pd.concat(geo, ignore_index=True).drop_duplicates()
    if municipios["CO_MUNICIPIO_LO"].duplicated().any():
        repetidos = municipios[municipios["CO_MUNICIPIO_LO"].duplicated(keep=False)]
        sys.exit("[ERRO] O mesmo CO_MUNICIPIO_LO aparece com nomes/UFs diferentes na "
                 f"tabela_aluno: {repetidos.head(4).to_dict('records')}")
    rel(f"[INFO] tabela_aluno: {lidas} linhas lidas, {len(alunos)} de curso e de "
        f"local de oferta mantidas, {len(qts)} contagens, "
        f"{len(municipios)} municípios de oferta.")
    return alunos, municipios.set_index("CO_MUNICIPIO_LO")


def ler_ies(origem, cos_ies, rel=print):
    """Cadastro de IES no layout legado: tabela_ies + corpo docente por IES."""
    ies = pd.read_csv(Path(origem) / ARQ["ies"], sep=";", encoding="utf-8-sig",
                      dtype=str, low_memory=False)
    for c in [c for c in ies.columns if c.startswith("QT_")]:
        ies[c] = contagem(ies[c], c)
    doc = pd.read_csv(Path(origem) / ARQ["docente"], sep=";", encoding="utf-8-sig",
                      dtype=str, low_memory=False,
                      usecols=["TP_NIVEL_AGREGACAO", "CO_IES"] + DOCENTE)
    doc = doc[doc["TP_NIVEL_AGREGACAO"] == "1"].drop(columns="TP_NIVEL_AGREGACAO")
    if doc["CO_IES"].duplicated().any():
        sys.exit("[ERRO] tabela_docente com mais de uma linha de nível 1 por IES.")
    for c in DOCENTE:
        doc[c] = contagem(doc[c], c)
    falhas = []
    d = (doc["QT_DOC_EX_FEMI"] + doc["QT_DOC_EX_MASC"] - doc["QT_DOC_TOTAL"]).abs()
    if (d.fillna(0) > 0).any():
        falhas.append(f"docentes: FEMI+MASC != TOTAL em {int((d > 0).sum())} IES")
    # Em exercício: em 2024 o cadastro trazia QT_DOC_TOTAL e QT_DOC_EXE iguais.
    doc["QT_DOC_EXE"] = doc["QT_DOC_TOTAL"]
    ies = ies.merge(doc, on="CO_IES", how="left")
    sem_doc = int(ies["QT_DOC_TOTAL"].isna().sum())
    if sem_doc:
        rel(f"[AVISO] {sem_doc} IES sem linha de docentes (QT_DOC_* vazios, não zero).")
    if cos_ies is not None:
        ies = ies[ies["CO_IES"].isin(cos_ies)].copy()
    return ies, falhas


class Traducao:
    """Tudo o que é preciso para gravar o layout legado, já conferido."""

    def __init__(self, curso, alunos, municipios, ies, qts):
        self.curso, self.alunos, self.municipios = curso, alunos, municipios
        self.ies, self.qts = ies, qts
        self.meta = curso[[c for c in IDENT + EXTRA if c in curso.columns]
                          ].set_index("CO_CURSO", drop=False)
        n = alunos["TP_NIVEL_AGREGACAO"]
        self.n2 = alunos[n == "2"].set_index("CO_CURSO")
        n3 = alunos[n == "3"]
        self.polos = n3[n3["TP_MODALIDADE_ENSINO"].isin(["2", "3"])]
        self.colunas = ([c for c in dict.fromkeys(
            ["NU_ANO_CENSO"] + GEO_LEGADO + ["TP_DIMENSAO"]
            + [c for c in IDENT if c != "NU_ANO_CENSO"]
            + EXTRA + ["QT_CURSO"] + list(VAGAS.values()) + qts)])

    # ── Camadas ──────────────────────────────────────────────────────────────
    def _cursos(self, modalidades, dimensao, com_geo):
        sel = self.curso[self.curso["TP_MODALIDADE_ENSINO"].isin(modalidades)]
        d = sel[[c for c in IDENT + EXTRA if c in sel.columns]].copy()
        for novo, antigo in zip(GEO_LEGADO, GEO_LO):
            d[novo] = sel[antigo].values if com_geo else pd.NA
        d["TP_DIMENSAO"] = dimensao
        d["QT_CURSO"] = sel["QT_CURSO"].values
        for velho, novo in VAGAS.items():
            d[novo] = sel[velho].values
        if com_geo:   # presencial: alunos do curso (nível 2)
            d = d.join(self.n2[self.qts], on="CO_CURSO")
        else:         # sede: como no 2024, não carrega alunos — os polos carregam
            for c in self.qts:
                d[c] = pd.array([0] * len(d), dtype="Int64")
        return d.reindex(columns=self.colunas)

    def presencial(self):
        return self._cursos(["1"], "1", com_geo=True)

    def sedes(self):
        return self._cursos(["2", "3"], "3", com_geo=False)

    def blocos_polos(self, tamanho=BLOCO):
        cols_meta = [c for c in IDENT + EXTRA if c != "CO_CURSO" and c in self.meta]
        for ini in range(0, len(self.polos), tamanho):
            p = self.polos.iloc[ini:ini + tamanho]
            d = self.meta[cols_meta].reindex(p["CO_CURSO"]).reset_index()
            # A modalidade é a do local de oferta (igual à do curso — conferido).
            d["TP_MODALIDADE_ENSINO"] = p["TP_MODALIDADE_ENSINO"].astype(str).values
            geo = self.municipios.reindex(p["CO_MUNICIPIO_LO"])
            for novo, antigo in zip(GEO_LEGADO, GEO_LO):
                d[novo] = (p["CO_MUNICIPIO_LO"].values if antigo == "CO_MUNICIPIO_LO"
                           else geo[antigo].values)
            d["TP_DIMENSAO"] = ["2" if pd.notna(u) else "4"
                                for u in p["SG_UF_LO"].astype(object)]
            d["QT_CURSO"] = 0
            for novo in VAGAS.values():
                d[novo] = 0
            for c in self.qts:
                d[c] = p[c].values
            yield d.reindex(columns=self.colunas)

    def blocos(self):
        yield self.presencial()
        yield self.sedes()
        yield from self.blocos_polos()

    # ── O que o layout reconstruído TEM de somar ─────────────────────────────
    def esperado(self):
        pres = self.n2[self.n2["TP_MODALIDADE_ENSINO"] == "1"]
        return {
            "QT_VG_TOTAL": int(self.curso["QT_VAGA_TOTAL"].sum()),
            "QT_CURSO": int(self.curso["QT_CURSO"].sum()),
            "QT_MAT": int(pres["QT_MAT"].sum() + self.polos["QT_MAT"].sum()),
            "QT_CONC": int(pres["QT_CONC"].sum() + self.polos["QT_CONC"].sum()),
        }


def conferir(tr, rel=print):
    """Conferências contra a própria fonte. Devolve a lista de falhas."""
    curso, n2, polos = tr.curso, tr.n2, tr.polos
    codigos = set(curso["CO_CURSO"])
    falhas = []

    if n2.index.duplicated().any():
        falhas.append("tabela_aluno com mais de uma linha de nível 2 por curso")
    if set(n2.index) != codigos:
        falhas.append(f"{len(codigos - set(n2.index))} curso(s) sem linha de nível 2 e "
                      f"{len(set(n2.index) - codigos)} linha(s) de nível 2 sem curso")
    cj = curso.set_index("CO_CURSO")
    pres = cj[cj["TP_MODALIDADE_ENSINO"] == "1"]
    turno = (pres["QT_VAGAS_TOTAL_DIURNO"] + pres["QT_VAGAS_TOTAL_NOTURNO"]
             - pres["QT_VAGA_TOTAL"]).abs().fillna(0)
    if (turno > 0).any():
        falhas.append(f"vagas presenciais: diurno + noturno != total em "
                      f"{int((turno > 0).sum())} curso(s) (o pct_noturno depende disso)")
    mod2 = n2["TP_MODALIDADE_ENSINO"].astype(str).reindex(cj.index)
    if (mod2 != cj["TP_MODALIDADE_ENSINO"]).any():
        falhas.append("modalidade do curso difere entre tabela_curso e tabela_aluno")
    for col_a, col_c, nome in (("QT_MAT", "QT_MATRICULA_TOTAL", "matrículas"),
                               ("QT_CONC", "QT_CONCLUINTE_TOTAL", "concluintes"),
                               ("QT_ING", "QT_INGRESSO_TOTAL", "ingressantes")):
        if col_a not in n2:
            continue
        dif = (n2[col_a].reindex(cj.index) - cj[col_c]).abs().fillna(0)
        if (dif > 0).any():
            falhas.append(f"{nome}: tabela_curso x tabela_aluno divergem em "
                          f"{int((dif > 0).sum())} curso(s) (soma abs {int(dif.sum())})")
    if {"QT_ING_FEM", "QT_ING_MASC"} <= set(n2.columns):
        d = (n2["QT_ING_FEM"] + n2["QT_ING_MASC"] - n2["QT_ING"]).abs()
        if (d.fillna(0) > 0).any():
            falhas.append(f"FEM+MASC != ING em {int((d > 0).sum())} curso(s) "
                          f"(separador de milhar não resolvido?)")
    # Polos: total nunca é suprimido; por curso, nunca pode superar o curso.
    for c in ("QT_MAT", "QT_CONC", "QT_ING"):
        if c not in polos:
            continue
        nulos = int(polos[c].isna().sum())
        if nulos:
            falhas.append(f"{c} vazio/suprimido em {nulos} polo(s): total não deveria sê-lo")
        soma = polos.groupby("CO_CURSO", observed=True)[c].sum()
        acima = soma > n2[c].reindex(soma.index)
        if acima.any():
            falhas.append(f"{c}: polos somam mais que o curso em {int(acima.sum())} curso(s)")
    for mod in ("2", "3"):
        s3 = int(polos[polos["TP_MODALIDADE_ENSINO"] == mod]["QT_MAT"].sum())
        s2 = int(n2[n2["TP_MODALIDADE_ENSINO"] == mod]["QT_MAT"].sum())
        if s3 < s2:
            rel(f"[AVISO] modalidade {mod}: polos somam {s3} de {s2} matrículas "
                f"(diferença {s2 - s3}).")
        else:
            rel(f"[OK] modalidade {mod}: polos somam exatamente as {s2} matrículas.")
    sem_mun = polos["SG_UF_LO"].notna() & polos["CO_MUNICIPIO_LO"].isna()
    if sem_mun.any():
        falhas.append(f"{int(sem_mun.sum())} polo(s) com UF e sem município")
    return falhas


def relatar_supressao(tr, rel=print):
    """Quanto do perfil de ingressantes está suprimido, por camada e modalidade."""
    perfil = [c for c in tr.qts if c.startswith("QT_ING_")]
    if not perfil:
        return
    pres = tr.n2[tr.n2["TP_MODALIDADE_ENSINO"] == "1"]
    for nome, d in (("cursos presenciais", pres), ("polos EaD/semi", tr.polos)):
        linhas = {c: int(d[c].isna().sum()) for c in perfil if d[c].isna().any()}
        rel(f"[INFO] Recortes suprimidos em {nome} ({len(d)} linhas): "
            + (", ".join(f"{c} {n}" for c, n in linhas.items()) or "nenhum"))


def traduzir(origem, rotulo=None, todos=False, qts=None, rel=print):
    curso = ler_curso(origem, rotulo, todos)
    codigos = None if todos else set(curso["CO_CURSO"])
    alunos, municipios = ler_aluno(origem, codigos, qts, rel)
    if todos:   # nível 2 é exaustivo: o curso que não está na tabela_curso aparece
        pass    # na conferência como "linha de nível 2 sem curso".
    qts = [c for c in alunos.columns if c.startswith("QT_")]
    ies, falhas_ies = ler_ies(origem, None if todos else set(curso["CO_IES"]), rel)
    tr = Traducao(curso, alunos, municipios, ies, qts)
    falhas = conferir(tr, rel) + falhas_ies
    if todos:
        sem_ies = set(curso["CO_IES"]) - set(ies["CO_IES"])
        if sem_ies:
            falhas.append(f"{len(sem_ies)} IES com curso e sem cadastro na tabela_ies")
    if falhas:
        sys.exit("[ABORTADO] O adaptador NÃO gerou arquivos: a tradução não fecha.\n  - "
                 + "\n  - ".join(falhas))
    relatar_supressao(tr, rel)
    return tr


def conferir_saida(somas, esperado):
    falhas = []
    for col, total in esperado.items():
        if int(somas.get(col, 0)) != total:
            falhas.append(f"{col}: layout reconstruído soma {int(somas.get(col, 0))}, "
                          f"fonte {total}")
    return falhas


def montar(origem, rotulo=None, rel=print, todos=False, qts=None):
    """Devolve (cursos_legado, ies_legado) em memória — para um curso ou testes."""
    tr = traduzir(origem, rotulo, todos, qts, rel)
    saida = pd.concat(list(tr.blocos()), ignore_index=True)
    somas = {c: saida[c].sum() for c in tr.esperado()}
    falhas = conferir_saida(somas, tr.esperado())
    if falhas:
        sys.exit("[ABORTADO] O adaptador NÃO gerou arquivos: a tradução não fecha.\n  - "
                 + "\n  - ".join(falhas))
    dims = saida["TP_DIMENSAO"].value_counts().to_dict()
    rel(f"[OK] {len(tr.curso)} cursos → {len(saida)} linhas {dims}")
    return saida, tr.ies


def _latin1(df):
    """Quantas células têm caractere fora do latin-1 (o ETL lê latin-1)."""
    fora = 0
    for c in df.select_dtypes(include=["object", "string"]).columns:
        # Sobre os valores distintos: são poucos milhares, as linhas são ~1 milhão.
        ruins = [t for t in df[c].dropna().astype(str).unique()
                 if t != t.encode("latin-1", "replace").decode("latin-1")]
        if ruins:
            fora += int(df[c].isin(ruins).sum())
    return fora


def gravar(tr, destino, ano="2025", rel=print):
    """Grava em blocos, confere as somas e só então dá o nome definitivo."""
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    final_cursos = destino / f"MICRODADOS_CADASTRO_CURSOS_{ano}.CSV"
    final_ies = destino / f"MICRODADOS_ED_SUP_IES_{ano}.CSV"
    tmp_cursos = final_cursos.with_suffix(".CSV.parcial")
    tmp_ies = final_ies.with_suffix(".CSV.parcial")

    somas, linhas, fora, dims = {}, 0, 0, {}
    with open(tmp_cursos, "w", encoding="latin-1", errors="replace", newline="") as f:
        for i, bloco in enumerate(tr.blocos()):
            fora += _latin1(bloco)
            for c in tr.esperado():
                somas[c] = somas.get(c, 0) + int(bloco[c].sum())
            for k, v in bloco["TP_DIMENSAO"].value_counts().items():
                dims[k] = dims.get(k, 0) + int(v)
            bloco.to_csv(f, sep=";", index=False, header=(i == 0))
            linhas += len(bloco)
    falhas = conferir_saida(somas, tr.esperado())
    if falhas:
        tmp_cursos.unlink(missing_ok=True)
        sys.exit("[ABORTADO] O adaptador NÃO gerou arquivos: a tradução não fecha.\n  - "
                 + "\n  - ".join(falhas))
    fora_ies = _latin1(tr.ies)
    tr.ies.to_csv(tmp_ies, sep=";", index=False, encoding="latin-1", errors="replace")
    os.replace(tmp_cursos, final_cursos)
    os.replace(tmp_ies, final_ies)
    for nome, n, f_ in ((final_cursos.name, linhas, fora), (final_ies.name, len(tr.ies), fora_ies)):
        rel(f"[OK] {nome} ({n} linhas)"
            + (f" — {f_} célula(s) com caractere fora do latin-1 trocado por '?'" if f_ else ""))
    rel(f"[OK] Camadas: {dict(sorted(dims.items()))} · somas conferidas: "
        + ", ".join(f"{k}={v}" for k, v in somas.items()))


def main():
    ap = argparse.ArgumentParser(description="Censo 2025 (7 tabelas) → layout legado do ETL")
    ap.add_argument("--origem", required=True, help="diretório 'dados' do Censo 2025")
    ap.add_argument("--saida", required=True, help="diretório de saída")
    alvo = ap.add_mutually_exclusive_group(required=True)
    alvo.add_argument("--todos", action="store_true",
                      help="todos os cursos (o que este observatório usa)")
    alvo.add_argument("--rotulo", help="trecho do rótulo CINE de um curso (ex.: FARMACIA)")
    ap.add_argument("--todas-colunas", action="store_true",
                    help="com --todos, traz as ~280 contagens de alunos, não só as do ETL "
                         "(exige vários GB de memória)")
    ap.add_argument("--ano", default="2025")
    a = ap.parse_args()
    qts = None if (a.rotulo or a.todas_colunas) else QT_ETL
    t0 = time.time()
    tr = traduzir(a.origem, a.rotulo, a.todos, qts)
    gravar(tr, a.saida, a.ano)
    print(f"[OK] Tradução concluída em {time.time() - t0:.0f} s.")


if __name__ == "__main__":
    main()
