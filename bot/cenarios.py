"""Laboratório de cenários: e se o robô vendesse com +5%?

Compara, em BTC e ETH (o que alguém escolheria em 2018, sem saber do futuro),
o que acontece com regras de saída diferentes. Tudo como o robô opera de
verdade: olha o fechamento uma vez por dia e executa na abertura seguinte,
com 0,25% de custo em cada compra e venda e o caixa parado na Binance (sem render).

Uso, na raiz do repositório:
    python -m bot.cenarios --offline   # usa os dados em cache da pesquisa
"""
import argparse
from dataclasses import dataclass

import pandas as pd

from .estrategia import RADAR, quer_estar_comprado
from .pesquisa import CUSTO, INICIO, curva_cdi, liquido, metricas, pct, simular, trecho

MOEDAS = ["BTC", "ETH"]


@dataclass(frozen=True)
class Cenario:
    nome: str
    entrada: str = "tendencia"     # "tendencia": só em rompimento de alta; "sempre": compra no dia seguinte
    alvo: float | None = None      # vende quando fechar X acima do preço de compra
    stop: float | None = None      # vende quando fechar X abaixo do preço de compra
    saida_tendencia: bool = False  # também vende pela regra de tendência (mínima de 10 dias)


# Definidos ANTES de ver o resultado.
CENARIOS = [
    Cenario("**Regra atual do robô (tendência)**", saida_tendencia=True),
    Cenario("Compra e vende com +5% (sem limite de perda)", entrada="sempre", alvo=0.05),
    Cenario("Compra e vende com +5% ou −5%", entrada="sempre", alvo=0.05, stop=0.05),
    Cenario("Entra na alta, vende com +5% (ou pela regra)", alvo=0.05, saida_tendencia=True),
    Cenario("Entra na alta, vende com +10% (ou pela regra)", alvo=0.10, saida_tendencia=True),
    Cenario("Entra na alta, vende com +20% (ou pela regra)", alvo=0.20, saida_tendencia=True),
]


def rompimentos(fechamento: pd.Series) -> pd.Series:
    """Dias de rompimento de alta da regra (fecha acima da máxima de 20 dias, média 20 > 50)."""
    maxima = fechamento.shift(1).rolling(RADAR.entrada, min_periods=RADAR.entrada).max()
    media_r = fechamento.ewm(span=RADAR.rapida, adjust=False).mean()
    media_l = fechamento.ewm(span=RADAR.lenta, adjust=False).mean()
    return (fechamento > maxima) & (media_r > media_l)


def simular_cenario(precos: dict, c: Cenario, custo: float = CUSTO, inicio: str = INICIO):
    """Devolve (patrimônio diário, lista de operações). Cada operação: (retorno, dias)."""
    datas = pd.date_range(pd.Timestamp(inicio), min(df.index.max() for df in precos.values()), freq="D")
    total, operacoes = [0.0] * len(datas), []
    for df in precos.values():
        rompe = rompimentos(df["close"]).to_dict()
        tendencia = quer_estar_comprado(df["close"], RADAR).to_dict()
        abre, fecha = df["open"].to_dict(), df["close"].to_dict()
        caixa, qtd, entrada, dia_entrada, ordem, ultimo = 1.0 / len(precos), 0.0, 0.0, None, None, None
        for i, d in enumerate(datas):
            if ordem and d in abre:
                o = abre[d]
                if ordem == "compra":
                    qtd, caixa, entrada, dia_entrada = caixa * (1 - custo) / o, 0.0, o, d
                else:
                    caixa, qtd = qtd * o * (1 - custo), 0.0
                    operacoes.append((o / entrada * (1 - custo) ** 2 - 1, (d - dia_entrada).days))
                ordem = None
            if d in fecha:
                ultimo = fecha[d]
                if not qtd:
                    if c.entrada == "sempre" or rompe.get(d, False):
                        ordem = "compra"
                else:
                    r = ultimo / entrada - 1
                    if (c.alvo is not None and r >= c.alvo) or (c.stop is not None and r <= -c.stop) or (
                            c.saida_tendencia and not tendencia.get(d, False)):
                        ordem = "venda"
            total[i] += caixa + (qtd * ultimo if qtd else 0.0)
        if qtd:  # operação ainda aberta: conta pelo preço de hoje
            operacoes.append((ultimo / entrada * (1 - custo) ** 2 - 1, (datas[-1] - dia_entrada).days))
    return pd.Series(total, index=datas), operacoes


def _linha(nome, pat, ops=None):
    m = metricas(pat)
    if ops:
        ganhos = sum(r > 0 for r, _ in ops)
        extra = (f"{len(ops)} | {ganhos / len(ops) * 100:.0f}% | {pct(min(r for r, _ in ops))} | "
                 f"{max(d for _, d in ops)} dias")
    else:
        extra = "— | — | — | —"
    return f"| {nome} | {pct(m['total'])} | {pct(m['ao_ano'])} | {pct(m['pior_queda'])} | {extra} |"


def relatorio_cenarios(precos: dict, cdi: pd.Series) -> str:
    periodos = [("De 2018 até hoje", None), ("De 2022 até hoje", "2022-01-01")]
    segurar = simular(precos, cdi, segurar=True, usar_cdi=False).patrimonio
    resultados = [(c.nome, *simular_cenario(precos, c)) for c in CENARIOS]
    cdi_b = curva_cdi(cdi, segurar.index)
    s = ["# Cenários: e se o robô vendesse com +5%?\n",
         f"Moedas: {', '.join(precos)}. Olha o fechamento uma vez por dia e executa na abertura seguinte. "
         f"Custo de 0,25% por compra e venda. Caixa parado na Binance, sem render.\n",
         "\"Pior operação\" é a maior perda numa única compra e venda. \"Mais longa\" é o maior tempo "
         "que uma compra ficou aberta, esperando a hora de vender.\n"]
    for titulo, ini in periodos:
        def corta(pat):
            return trecho(pat, ini) if ini else pat / pat.iloc[0]

        s.append(f"## {titulo}\n")
        s.append("| cenário | no período | ao ano | pior queda | operações | com lucro | pior operação | mais longa |")
        s.append("|---|---:|---:|---:|---:|---:|---:|---:|")
        s.append(_linha("CDI líquido (referência)", liquido(corta(cdi_b))))
        s.append(_linha("Só segurar", corta(segurar)))
        for nome, pat, ops in resultados:
            s.append(_linha(nome, corta(pat), ops if ini is None else None))
        s.append("")
    s.append("As colunas de operações aparecem só no período todo.\n")
    return "\n".join(s)


def main():
    from .dados import cdi_diario, precos_em_reais
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--offline", action="store_true", help="usa só os dados em cache")
    a = ap.parse_args()
    precos = precos_em_reais(MOEDAS, atualizar=not a.offline)
    print(relatorio_cenarios(precos, cdi_diario(atualizar=not a.offline)))


if __name__ == "__main__":
    main()
