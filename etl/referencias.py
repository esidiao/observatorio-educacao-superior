"""
Referências geográficas oficiais compartilhadas pelo ETL.
Fonte: IBGE (malha municipal e estimativas populacionais).
"""

CAPITAIS = {
    "AC": "Rio Branco",     "AL": "Maceió",        "AM": "Manaus",
    "AP": "Macapá",         "BA": "Salvador",      "CE": "Fortaleza",
    "DF": "Brasília",       "ES": "Vitória",       "GO": "Goiânia",
    "MA": "São Luís",       "MG": "Belo Horizonte","MS": "Campo Grande",
    "MT": "Cuiabá",         "PA": "Belém",         "PB": "João Pessoa",
    "PE": "Recife",         "PI": "Teresina",      "PR": "Curitiba",
    "RJ": "Rio de Janeiro", "RN": "Natal",         "RO": "Porto Velho",
    "RR": "Boa Vista",      "RS": "Porto Alegre",  "SC": "Florianópolis",
    "SE": "Aracaju",        "SP": "São Paulo",     "TO": "Palmas",
}

# Municípios por UF (IBGE) — soma = 5570
MUN_TOTAL_UF = {
    "AC": 22,  "AL": 102, "AM": 62,  "AP": 16,  "BA": 417, "CE": 184,
    "DF": 1,   "ES": 78,  "GO": 246, "MA": 217, "MG": 853, "MS": 79,
    "MT": 141, "PA": 144, "PB": 223, "PE": 185, "PI": 224, "PR": 399,
    "RJ": 92,  "RN": 167, "RO": 52,  "RR": 15,  "RS": 497, "SC": 295,
    "SE": 75,  "SP": 645, "TO": 139,
}

NOME_UF = {
    "AC": "Acre",      "AL": "Alagoas",       "AM": "Amazonas",
    "AP": "Amapá",     "BA": "Bahia",         "CE": "Ceará",
    "DF": "Distrito Federal", "ES": "Espírito Santo", "GO": "Goiás",
    "MA": "Maranhão",  "MG": "Minas Gerais",  "MS": "Mato Grosso do Sul",
    "MT": "Mato Grosso", "PA": "Pará",        "PB": "Paraíba",
    "PE": "Pernambuco","PI": "Piauí",         "PR": "Paraná",
    "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte", "RO": "Rondônia",
    "RR": "Roraima",   "RS": "Rio Grande do Sul", "SC": "Santa Catarina",
    "SE": "Sergipe",   "SP": "São Paulo",     "TO": "Tocantins",
}

REGIAO_UF = {
    "AC": "Norte", "AP": "Norte", "AM": "Norte", "PA": "Norte",
    "RO": "Norte", "RR": "Norte", "TO": "Norte",
    "AL": "Nordeste", "BA": "Nordeste", "CE": "Nordeste", "MA": "Nordeste",
    "PB": "Nordeste", "PE": "Nordeste", "PI": "Nordeste", "RN": "Nordeste",
    "SE": "Nordeste",
    "DF": "Centro-Oeste", "GO": "Centro-Oeste", "MT": "Centro-Oeste",
    "MS": "Centro-Oeste",
    "ES": "Sudeste", "MG": "Sudeste", "RJ": "Sudeste", "SP": "Sudeste",
    "PR": "Sul", "RS": "Sul", "SC": "Sul",
}

# População residente estimada por UF, por ano — IBGE, agregado 6579 (variável
# 9324). O denominador acompanha a edição do Censo, como em
# etl/populacao_municipal.py: dividir vagas de 2025 por habitantes de 2024 poria
# dois momentos na mesma razão.
#
# 2024: como versionado desde a primeira publicação. A API do IBGE consultada em
# 2026-11-26 devolve 2024 revisado para cinco UFs (MA, MS, PB, RS, TO); o valor
# antigo fica aqui porque é o que os números de 2024 já publicados usaram.
# 2025: consultado na mesma API em 2026-11-26 (soma 213.421.037).
POPULACAO_UF_POR_ANO = {
    2024: {
        "AC": 880631,    "AL": 3220104,   "AM": 4281209,   "AP": 802837,
        "BA": 14850513,  "CE": 9233656,   "DF": 2982818,   "ES": 4102129,
        "GO": 7350483,   "MA": 6800605,   "MG": 21322691,  "MS": 2833742,
        "MT": 3836399,   "PA": 8664306,   "PB": 4030961,   "PE": 9539029,
        "PI": 3375646,   "PR": 11824665,  "RJ": 17219679,  "RN": 3446071,
        "RO": 1746227,   "RR": 716793,    "RS": 10882965,  "SC": 8058441,
        "SE": 2291077,   "SP": 45973194,  "TO": 1607363,
    },
    2025: {
        "AC": 884372,    "AL": 3220848,   "AM": 4321616,   "AP": 806517,
        "BA": 14870907,  "CE": 9268836,   "DF": 2996899,   "ES": 4126854,
        "GO": 7423629,   "MA": 7018211,   "MG": 21393441,  "MS": 2924631,
        "MT": 3893659,   "PA": 8711196,   "PB": 4164468,   "PE": 9562007,
        "PI": 3384547,   "PR": 11890517,  "RJ": 17223547,  "RN": 3455236,
        "RO": 1751950,   "RR": 738772,    "RS": 11233263,  "SC": 8187029,
        "SE": 2299425,   "SP": 46081801,  "TO": 1586859,
    },
}
# Compatibilidade: quem não sabe o ano recebe a estimativa mais recente.
POPULACAO_UF = POPULACAO_UF_POR_ANO[max(POPULACAO_UF_POR_ANO)]


def populacao_uf(ano):
    """(população por UF, ano da estimativa) para a edição do Censo `ano`.

    Sem estimativa para o ano exato, usa a mais próxima e AVISA: a razão
    passa a misturar dois momentos, e quem lê o log precisa saber.
    """
    ano = int(ano)
    if ano in POPULACAO_UF_POR_ANO:
        return POPULACAO_UF_POR_ANO[ano], ano
    proximo = min(POPULACAO_UF_POR_ANO, key=lambda a: (abs(a - ano), -a))
    print(f"[AVISO] Sem estimativa de população por UF para {ano}; usando {proximo}.")
    return POPULACAO_UF_POR_ANO[proximo], proximo


def normalizar_nome(nome):
    """Uppercase sem acentos — para casar nomes de município entre fontes."""
    import unicodedata
    s = unicodedata.normalize("NFD", str(nome).upper())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def slug_municipio(nome):
    """Nome de município → slug seguro para nome de arquivo/URL."""
    base = normalizar_nome(nome)
    return "".join(c if c.isalnum() else "_" for c in base).strip("_")
