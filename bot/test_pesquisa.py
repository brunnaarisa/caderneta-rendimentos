"""Testes com dados inventados (rodar na raiz: python -m pytest bot -q)."""
import numpy as np
import pandas as pd
import pytest

from bot import dados
from bot.estrategia import RADAR, Params, quer_estar_comprado
from bot.pesquisa import CUSTO, metricas, relatorio, simular, walk_forward


def serie(fechamentos, inicio="2017-10-01"):
    datas = pd.date_range(inicio, periods=len(fechamentos), freq="D")
    c = pd.Series(fechamentos, index=datas, dtype=float)
    return pd.DataFrame({"open": c.shift(1).fillna(c.iloc[0]), "close": c})


def sobe_e_cai(plano=100, dias_plano=150, alta=30, queda=30):
    p = [100.0] * dias_plano
    for _ in range(alta):
        p.append(p[-1] * 1.02)
    for _ in range(queda):
        p.append(p[-1] * 0.97)
    return p


def sem_cdi(datas):
    return pd.Series(0.0, index=datas)


def test_compra_na_abertura_do_dia_seguinte_e_sai_na_queda():
    df = serie(sobe_e_cai())
    cdi = sem_cdi(df.index)
    r = simular({"X": df}, cdi, RADAR, inicio="2018-01-01")
    assert len(r.operacoes) == 1
    # O sinal sai no fechamento do 1º dia de alta (102); compra na abertura seguinte, que é 102.
    dia_sinal = df.index[150]
    assert quer_estar_comprado(df["close"], RADAR)[dia_sinal]
    assert not quer_estar_comprado(df["close"], RADAR)[df.index[149]]
    compra = df["open"].iloc[151]
    assert compra == pytest.approx(102.0)
    # Saída: primeiro fechamento abaixo da mínima de 10 dias; vende na abertura seguinte.
    q = quer_estar_comprado(df["close"], RADAR)
    dia_saida = q[q.index > dia_sinal].idxmin()
    venda = df["open"].iloc[df.index.get_loc(dia_saida) + 1]
    assert r.operacoes[0] == pytest.approx(venda / compra * (1 - CUSTO) ** 2 - 1)


def test_dinheiro_parado_rende_cdi():
    df = serie([100.0] * 400)
    cdi = pd.Series(0.001, index=df.index)
    r = simular({"X": df}, cdi, RADAR, inicio="2018-01-01")
    dias = len(r.patrimonio)
    assert r.operacoes == []
    assert r.patrimonio.iloc[-1] == pytest.approx(1.001 ** dias)
    sem = simular({"X": df}, cdi, RADAR, usar_cdi=False, inicio="2018-01-01")
    assert sem.patrimonio.iloc[-1] == pytest.approx(1.0)


def test_segurar_compra_uma_vez_e_fica():
    df = serie(sobe_e_cai())
    r = simular({"X": df}, sem_cdi(df.index), segurar=True, inicio="2018-01-01")
    compra = df.loc["2018-01-02", "open"]
    assert r.patrimonio.iloc[-1] == pytest.approx(df["close"].iloc[-1] / compra * (1 - CUSTO))


def test_nao_entra_em_alta_que_comecou_antes():
    # A alta começa antes do início da simulação: a regra não deve comprar no meio dela.
    df = serie(sobe_e_cai(dias_plano=80))
    r = simular({"X": df}, sem_cdi(df.index), RADAR, inicio="2018-01-01")
    assert df.index[80] < pd.Timestamp("2018-01-01") < df.index[105]
    assert r.operacoes == []


def test_moeda_que_ainda_nao_existia_fica_em_caixa():
    velha = serie([100.0] * 600)
    nova = serie([50.0] * 200, inicio="2019-01-01")
    cdi = pd.Series(0.001, index=velha.index)
    r = simular({"A": velha, "B": nova}, cdi, segurar=True, inicio="2018-01-01")
    # Antes de B existir, metade da carteira está em caixa rendendo CDI.
    assert r.exposicao[pd.Timestamp("2018-06-01")] == pytest.approx(0.5, abs=0.05)


def test_walk_forward_escolhe_so_com_o_passado():
    datas = pd.date_range("2018-01-01", "2020-12-31", freq="D")
    bom_antes = pd.Series(np.where(datas.year < 2020, 1.001, 0.999), index=datas).cumprod()
    bom_depois = pd.Series(np.where(datas.year < 2020, 0.9995, 1.003), index=datas).cumprod()
    a, b = Params(entrada=10), Params(entrada=55)
    pat, escolhas = walk_forward({a: bom_antes, b: bom_depois})
    assert escolhas == {2020: a}  # em 2020 só sabia que A tinha ido melhor
    assert metricas(pat)["total"] < 0


def test_precos_convertidos_para_reais_com_dolar_do_dia(monkeypatch):
    datas = pd.date_range("2024-01-05", periods=4, freq="D")  # sexta a segunda
    usdt = pd.DataFrame({"open": [10.0] * 4, "high": [10.0] * 4, "low": [10.0] * 4, "close": [10.0] * 4}, index=datas)
    dolar = pd.Series([5.0, 6.0], index=pd.to_datetime(["2024-01-05", "2024-01-08"]))
    monkeypatch.setattr(dados, "candles_usdt", lambda m, atualizar=True: usdt)
    monkeypatch.setattr(dados, "serie_bcb", lambda *a, **k: dolar)
    p = dados.precos_em_reais(["X"], atualizar=False)["X"]
    assert list(p["close"]) == [50.0, 50.0, 50.0, 60.0]  # fim de semana usa o dólar de sexta


def test_relatorio_completo_roda():
    rng = np.random.default_rng(7)
    precos = {}
    for nome in ["A", "B", "C"]:
        r = rng.normal(0.001, 0.04, 1600)
        precos[nome] = serie(list(100 * np.exp(np.cumsum(r))))
    cdi = pd.Series(0.0004, index=pd.date_range("2017-01-01", "2023-12-31", freq="B"))
    texto = relatorio(precos, cdi)
    assert "## Veredito" in texto
    assert "Fora da amostra" in texto
    assert "nan%" not in texto.lower() and "inf%" not in texto.lower()


def test_veredito_usa_caixa_parado_na_binance_por_padrao():
    rng = np.random.default_rng(3)
    precos = {n: serie(list(100 * np.exp(np.cumsum(rng.normal(0.0, 0.04, 1600))))) for n in ["A", "B"]}
    cdi = pd.Series(0.0005, index=pd.date_range("2017-01-01", "2023-12-31", freq="B"))
    realista = relatorio(precos, cdi)
    otimista = relatorio(precos, cdi, caixa_cdi=True)
    assert "| Tendência (caixa parado na Binance) |" in realista
    assert "| Tendência + CDI no caixa |" in otimista
    assert realista != otimista
