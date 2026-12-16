"""Pesquisa: seguir tendência em cripto rende mais do que deixar o dinheiro no CDI?

Os critérios de aprovação (CRITERIOS) foram definidos ANTES de ver qualquer
resultado. Se a estratégia não passar, o robô não é construído.

Uso, na raiz do repositório:
    python -m bot.pesquisa             # baixa/atualiza os dados e gera bot/relatorio.md
    python -m bot.pesquisa --offline   # usa só os dados que já estão em cache
"""
import argparse
import itertools
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .estrategia import RADAR, Params, quer_estar_comprado

CUSTO = 0.0025        # por compra e por venda: taxa (Binance cobra 0,1%) + deslizamento, com folga
IR_RENDA_FIXA = 0.15  # IR de um CDB/caixinha depois de 2 anos, cobrado no resgate
# Na Binance, real parado não rende. O veredito usa esse cenário realista;
# o cenário com CDI no caixa aparece só para comparação.
CAIXA_RENDE_CDI = False
INICIO = "2018-01-01"

CRITERIOS = {
    "premio": 0.03,        # ganhar do CDI líquido por 3 p.p. ao ano, em teste fora da amostra
    "pior_queda": -0.35,   # a carteira não pode cair mais que 35% do pico
    "robustez": 0.60,      # 60% das variações de parâmetro também precisam ganhar do CDI líquido
}

# Variações testadas. Médias fixas em 20/50; muda só o que mais pesa no resultado.
GRADE = [Params(entrada=e, saida=s, filtro_media=f)
         for e, s, f in itertools.product([10, 20, 30, 55], [5, 10, 20], [True, False]) if s <= e]


@dataclass
class Resultado:
    patrimonio: pd.Series   # valor diário da carteira (começa em 1)
    operacoes: list         # retorno de cada operação, já com custos
    exposicao: pd.Series    # fração do patrimônio comprada em cripto


def calendario(precos: dict, inicio: str = INICIO) -> pd.DatetimeIndex:
    fim = min(df.index.max() for df in precos.values())
    return pd.date_range(pd.Timestamp(inicio), fim, freq="D")


def simular(precos: dict, cdi: pd.Series, p: Params = RADAR, custo: float = CUSTO,
            usar_cdi: bool = True, segurar: bool = False, inicio: str = INICIO) -> Resultado:
    """Carteira dividida em partes iguais, uma por moeda.

    - Decide no fechamento do dia e executa na ABERTURA do dia seguinte.
    - Dinheiro fora do mercado rende CDI (usar_cdi=True) ou zero, como no Radar.
    - Moeda que ainda não existia fica com a sua parte em caixa.
    - Só entra em sinais novos: quem começa no meio de uma alta espera a próxima.
    """
    datas = calendario(precos, inicio)
    rend = cdi.reindex(datas).fillna(0.0).to_numpy() if usar_cdi else [0.0] * len(datas)
    n = len(precos)
    total, comprado, operacoes = [0.0] * len(datas), [0.0] * len(datas), []
    for df in precos.values():
        quer = pd.Series(True, index=df.index) if segurar else quer_estar_comprado(df["close"], p)
        antes = quer[quer.index < datas[0]]
        # Começou no meio de uma alta? Espera a regra sair e entrar de novo.
        esperando_virada = bool(antes.iloc[-1]) if len(antes) and not segurar else False
        quer, abre, fecha = quer.to_dict(), df["open"].to_dict(), df["close"].to_dict()
        caixa, qtd, entrada, ordem, ultimo = 1.0 / n, 0.0, 0.0, None, None
        for i, d in enumerate(datas):
            if ordem and d in abre:
                o = abre[d]
                if ordem == "compra":
                    qtd, caixa, entrada = caixa * (1 - custo) / o, 0.0, o
                else:
                    caixa, qtd = qtd * o * (1 - custo), 0.0
                    operacoes.append(o / entrada * (1 - custo) ** 2 - 1)
                ordem = None
            caixa *= 1 + rend[i]
            if d in fecha:
                ultimo = fecha[d]
                q = bool(quer.get(d, False))
                ordem = None
                if esperando_virada:
                    esperando_virada = q
                elif q and qtd == 0:
                    ordem = "compra"
                elif not q and qtd > 0:
                    ordem = "venda"
            em_cripto = qtd * ultimo if qtd else 0.0
            total[i] += caixa + em_cripto
            comprado[i] += em_cripto
        if qtd:  # operação ainda aberta: entra nas contas pelo preço de hoje
            operacoes.append(ultimo / entrada * (1 - custo) ** 2 - 1)
    pat = pd.Series(total, index=datas)
    return Resultado(pat, operacoes, pd.Series(comprado, index=datas) / pat)


def curva_cdi(cdi: pd.Series, datas: pd.DatetimeIndex) -> pd.Series:
    return (1 + cdi.reindex(datas).fillna(0.0)).cumprod()


def liquido(pat: pd.Series, ir: float = IR_RENDA_FIXA) -> pd.Series:
    """Quanto sobraria resgatando em cada dia, com IR sobre o ganho."""
    base = pat.iloc[0]
    return base + (pat - base) * (1 - ir)


def metricas(pat: pd.Series) -> dict:
    anos = max((pat.index[-1] - pat.index[0]).days, 1) / 365.25
    total = pat.iloc[-1] / pat.iloc[0] - 1
    return {"total": total, "ao_ano": (1 + total) ** (1 / anos) - 1,
            "pior_queda": float((pat / pat.cummax() - 1).min())}


def trecho(pat: pd.Series, ini=None, fim=None) -> pd.Series:
    s = pat
    if ini is not None:
        s = s[s.index >= pd.Timestamp(ini)]
    if fim is not None:
        s = s[s.index < pd.Timestamp(fim)]
    return s / s.iloc[0]


def nota(pat: pd.Series) -> float:
    """Usada para escolher parâmetros: retorno ao ano dividido pela pior queda."""
    m = metricas(pat)
    return m["ao_ano"] / max(abs(m["pior_queda"]), 0.01)


def walk_forward(curvas: dict, min_anos: int = 2):
    """A cada ano, escolhe os parâmetros SÓ com os anos anteriores e aplica no ano seguinte.

    É o teste mais honesto: simula alguém que não sabia o futuro.
    """
    idx = next(iter(curvas.values())).index
    partes, escolhas = [], {}
    for ano in sorted(set(idx.year)):
        ini = pd.Timestamp(f"{ano}-01-01")
        if (ini - idx[0]).days < 365 * min_anos:
            continue
        melhor = max(curvas, key=lambda p: nota(curvas[p][curvas[p].index < ini]))
        escolhas[ano] = melhor
        c = curvas[melhor]
        pedaco = c[(c.index >= ini - pd.Timedelta(days=1)) & (c.index < pd.Timestamp(f"{ano + 1}-01-01"))]
        partes.append(pedaco.pct_change().dropna())
    retornos = pd.concat(partes)
    inicio = retornos.index[0] - pd.Timedelta(days=1)
    pat = pd.concat([pd.Series([1.0], index=[inicio]), (1 + retornos).cumprod()])
    return pat, escolhas


# ---------------------------------------------------------------- relatório

def pct(x: float) -> str:
    return f"{x * 100:+.1f}%".replace(".", ",")


def _linha(nome: str, pat: pd.Series) -> str:
    m = metricas(pat)
    return f"| {nome} | {pct(m['total'])} | {pct(m['ao_ano'])} | {pct(m['pior_queda'])} |"


def _tabela(linhas: list) -> str:
    return "\n".join(["| | no período | ao ano | pior queda |", "|---|---:|---:|---:|"] + linhas)


def relatorio(precos: dict, cdi: pd.Series, hoje: str = "", caixa_cdi: bool = CAIXA_RENDE_CDI) -> str:
    datas = calendario(precos)
    cdi_b = curva_cdi(cdi, datas)
    segurar = simular(precos, cdi, segurar=True, usar_cdi=caixa_cdi).patrimonio
    radar_zero = simular(precos, cdi, RADAR, usar_cdi=False)
    radar_cdi = simular(precos, cdi, RADAR, usar_cdi=True)
    radar = radar_cdi if caixa_cdi else radar_zero
    nome = "Tendência + CDI no caixa" if caixa_cdi else "Tendência (caixa parado na Binance)"
    curvas = {p: (radar.patrimonio if p == RADAR else simular(precos, cdi, p, usar_cdi=caixa_cdi).patrimonio)
              for p in GRADE}

    wf, escolhas = walk_forward(curvas)
    ini_wf = wf.index[0]
    ano_wf = min(escolhas)
    cdi_liq_wf = liquido(trecho(cdi_b, ini_wf))
    m_wf, m_cdi_wf = metricas(wf), metricas(cdi_liq_wf)

    meio = datas[0] + (datas[-1] - datas[0]) / 2
    metades = [(datas[0], meio), (meio, None)]
    vence_metades = all(
        metricas(trecho(radar.patrimonio, a, b))["ao_ano"] > metricas(liquido(trecho(cdi_b, a, b)))["ao_ano"]
        for a, b in metades)

    cdi_liq_ao_ano = metricas(liquido(cdi_b))["ao_ano"]
    acima = [metricas(c)["ao_ano"] - cdi_liq_ao_ano for c in curvas.values()]
    robustez = sum(a > 0 for a in acima) / len(acima)

    checks = [
        (f"Fora da amostra, ganha do CDI líquido por {CRITERIOS['premio'] * 100:.0f} p.p. ao ano ou mais",
         m_wf["ao_ano"] - m_cdi_wf["ao_ano"] >= CRITERIOS["premio"],
         f"{pct(m_wf['ao_ano'])} contra {pct(m_cdi_wf['ao_ano'])} ao ano"),
        (f"A carteira nunca cai mais que {abs(CRITERIOS['pior_queda']) * 100:.0f}% do pico",
         m_wf["pior_queda"] >= CRITERIOS["pior_queda"], pct(m_wf["pior_queda"])),
        ("Ganha do CDI líquido nas duas metades do período", vence_metades, ""),
        (f"Pelo menos {CRITERIOS['robustez'] * 100:.0f}% das variações ganham do CDI líquido",
         robustez >= CRITERIOS["robustez"], f"{robustez * 100:.0f}% ({sum(a > 0 for a in acima)} de {len(acima)})"),
    ]
    aprovada = all(ok for _, ok, _ in checks)

    ops = radar.operacoes
    ganhos = [o for o in ops if o > 0]
    s = []
    s.append("# Pesquisa: seguir tendência em cripto × deixar no CDI\n")
    s.append(f"Moedas: {', '.join(precos)} (parte igual para cada). Período: {datas[0]:%d/%m/%Y} a "
             f"{datas[-1]:%d/%m/%Y}. Custo de {str(round(CUSTO * 100, 2)).replace(".", ",")}% em cada compra e venda. "
             f"Preços da Binance em USDT convertidos pelo dólar do dia.{(' Gerado em ' + hoje + '.') if hoje else ''}\n")
    s.append(f"## Veredito: {'✅ APROVADA' if aprovada else '❌ REPROVADA'}\n")
    s.append("Critérios definidos antes de ver o resultado:\n")
    s += [f"- {'✅' if ok else '❌'} {nome}{(': ' + det) if det else ''}" for nome, ok, det in checks]

    s.append("\n## 1. Período todo\n")
    s.append(_tabela([
        _linha("CDI (bruto)", cdi_b),
        _linha("CDI líquido (IR 15%)", liquido(cdi_b)),
        _linha("Só segurar as moedas", segurar),
        _linha(("**" if not caixa_cdi else "") + "Tendência, caixa parado na Binance (rende zero)"
               + ("**" if not caixa_cdi else ""), radar_zero.patrimonio),
        _linha(("**" if caixa_cdi else "") + "Tendência, caixa rendendo CDI (comparação)"
               + ("**" if caixa_cdi else ""), radar_cdi.patrimonio),
    ]))
    s.append(f"\nTempo médio com dinheiro em cripto: {radar.exposicao.mean() * 100:.0f}% do patrimônio.\n")

    s.append(f"## 2. Fora da amostra ({ano_wf} em diante)\n")
    s.append("A cada ano, os parâmetros foram escolhidos olhando só os anos anteriores.\n")
    s.append(_tabela([
        _linha("CDI líquido", cdi_liq_wf),
        _linha("Só segurar", trecho(segurar, ini_wf)),
        _linha("**Tendência escolhida sem ver o futuro**", wf),
    ]))
    s.append("\n" + "\n".join(f"- {ano}: {p.nome()}" for ano, p in escolhas.items()) + "\n")

    s.append("## 3. Duas metades\n")
    for a, b in metades:
        fim_txt = f"{(b - pd.Timedelta(days=1)):%m/%Y}" if b is not None else "hoje"
        s.append(f"**{a:%m/%Y} a {fim_txt}**\n")
        s.append(_tabela([
            _linha("CDI líquido", liquido(trecho(cdi_b, a, b))),
            _linha("Só segurar", trecho(segurar, a, b)),
            _linha(nome, trecho(radar.patrimonio, a, b)),
        ]) + "\n")

    s.append("## 4. Ano a ano\n")
    s.append(f"| ano | {nome} | CDI líquido | só segurar |\n|---|---:|---:|---:|")
    for ano in sorted(set(datas.year)):
        a, b = f"{ano}-01-01", f"{ano + 1}-01-01"
        s.append(f"| {ano} | {pct(metricas(trecho(radar.patrimonio, a, b))['total'])} | "
                 f"{pct(metricas(liquido(trecho(cdi_b, a, b)))['total'])} | "
                 f"{pct(metricas(trecho(segurar, a, b))['total'])} |")

    s.append("\n## 5. Robustez: e se os números da regra fossem outros?\n")
    s.append("Uma regra boa continua boa com números parecidos. Se só uma combinação funciona, foi sorte.\n")
    s.append("| variação | ao ano | acima do CDI líquido | pior queda |\n|---|---:|---:|---:|")
    for p, c in curvas.items():
        m = metricas(c)
        marca = " (Radar)" if p == RADAR else ""
        s.append(f"| {p.nome()}{marca} | {pct(m['ao_ano'])} | {pct(m['ao_ano'] - cdi_liq_ao_ano)} | {pct(m['pior_queda'])} |")

    s.append("\n## 6. Operações da regra do Radar\n")
    if ops:
        s.append(f"{len(ops)} operações · {len(ganhos) / len(ops) * 100:.0f}% com lucro · média {pct(sum(ops) / len(ops))} · "
                 f"maior ganho {pct(max(ops))} · maior perda {pct(min(ops))}\n")

    s.append("## Limites deste teste\n")
    s.append("- As moedas são as que sobreviveram até hoje. Moedas que quebraram (LUNA, FTT) teriam piorado o resultado.\n"
             "- Não desconta IR de cripto: vendas de até R$ 35 mil por mês são isentas, acima disso paga 15% sobre o lucro.\n"
             + ("- O cenário principal supõe o caixa parado na Binance, sem render. Render CDI exigiria tirar o dinheiro\n"
                "  da corretora entre as operações.\n" if not caixa_cdi else
                "- O cenário principal supõe que o dinheiro parado rende 100% do CDI, o que exige deixá-lo fora da corretora.\n") +
             "- Resultado passado não garante resultado futuro.\n")
    return "\n".join(s)


def main():
    from .dados import cdi_diario, precos_em_reais
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--offline", action="store_true", help="usa só os dados em cache")
    a = ap.parse_args()
    precos = precos_em_reais(atualizar=not a.offline)
    cdi = cdi_diario(atualizar=not a.offline)
    texto = relatorio(precos, cdi, hoje=pd.Timestamp.now().strftime("%d/%m/%Y"))
    (Path(__file__).parent / "relatorio.md").write_text(texto, encoding="utf-8")
    print(texto)


if __name__ == "__main__":
    main()
