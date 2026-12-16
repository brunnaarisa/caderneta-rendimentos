"""Testes do robô em simulação, sem internet (python -m pytest bot -q)."""
import datetime as dt

import pandas as pd
import pytest

from bot import robo


@pytest.fixture(autouse=True)
def arquivos_temporarios(tmp_path, monkeypatch):
    monkeypatch.setattr(robo, "ARQ_ESTADO", tmp_path / "estado.json")
    monkeypatch.setattr(robo, "ARQ_REGISTRO", tmp_path / "registro.csv")


def mercado(fechamentos_por_dia):
    """Simula a Binance: no dia i, existem os fechamentos 0..i-1 e o preço atual é o último."""
    datas = pd.date_range("2024-01-01", periods=len(fechamentos_por_dia), freq="D")
    tudo = pd.Series(fechamentos_por_dia, index=datas, dtype=float)
    estado = {"i": 0}

    def candles(par, agora):
        return tudo.iloc[:estado["i"]]

    def preco(par):
        return float(tudo.iloc[estado["i"] - 1])

    return estado, candles, preco


def rodar_dias(precos, de, ate):
    estado, candles, preco = mercado(precos)
    msgs = []
    for i in range(de, ate):
        estado["i"] = i
        agora = dt.datetime(2024, 1, 1, 0, 7, tzinfo=dt.timezone.utc) + dt.timedelta(days=i)
        robo.rodar(agora, candles, preco, msgs.append)
    return msgs


def subida_e_queda(dias_plano=150):
    p = [100.0] * dias_plano
    for _ in range(30):
        p.append(p[-1] * 1.02)
    for _ in range(30):
        p.append(p[-1] * 0.97)
    return p


def test_primeira_execucao_avisa_que_ligou_sem_comprar():
    msgs = rodar_dias(subida_e_queda(), 100, 101)
    assert len(msgs) == 1 and "ligado" in msgs[0]
    assert robo.carregar_estado()["patrimonio"] == pytest.approx(robo.CAPITAL_INICIAL)


def test_compra_no_sinal_novo_e_vende_na_queda():
    msgs = rodar_dias(subida_e_queda(), 100, 210)
    compras = [m for m in msgs if "COMPRA" in m]
    vendas = [m for m in msgs if "VENDA" in m]
    assert len(compras) == 2 and len(vendas) == 2  # uma por moeda (BTC e ETH usam a mesma série aqui)
    assert "Resultado da operação" in vendas[0]
    est = robo.carregar_estado()
    assert all(m["qtd"] == 0 for m in est["moedas"].values())


def test_nao_entra_numa_alta_que_ja_estava_em_andamento():
    msgs = rodar_dias(subida_e_queda(), 160, 175)  # liga no meio da subida
    assert not any("COMPRA" in m for m in msgs)
    est = robo.carregar_estado()
    assert all(m["esperando_virada"] for m in est["moedas"].values())


def test_rodar_duas_vezes_no_mesmo_dia_nao_repete_operacao():
    estado, candles, preco = mercado(subida_e_queda())
    msgs = []
    for i in list(range(100, 152)) + [151]:  # o dia 151 roda duas vezes
        estado["i"] = i
        agora = dt.datetime(2024, 1, 1, 0, 7, tzinfo=dt.timezone.utc) + dt.timedelta(days=i)
        robo.rodar(agora, candles, preco, msgs.append)
    assert sum("COMPRA" in m for m in msgs) == 2


def test_resumo_toda_segunda():
    msgs = rodar_dias([100.0] * 200, 100, 115)
    resumos = [m for m in msgs if "Resumo da semana" in m]
    assert len(resumos) == 2  # duas segundas-feiras em duas semanas
    assert "entra se fechar acima de" in resumos[0]


def test_candles_em_andamento_ficam_de_fora(monkeypatch):
    agora = dt.datetime(2024, 1, 3, 0, 7, tzinfo=dt.timezone.utc)
    ms = lambda d: int(pd.Timestamp(d).timestamp() * 1000)
    resposta = [
        [ms("2024-01-01"), "1", "1", "1", "10", "0", ms("2024-01-01 23:59:59.999")],
        [ms("2024-01-02"), "1", "1", "1", "11", "0", ms("2024-01-02 23:59:59.999")],
        [ms("2024-01-03"), "1", "1", "1", "12", "0", ms("2024-01-03 23:59:59.999")],  # ainda aberto
    ]
    monkeypatch.setattr(robo, "_get_json", lambda url: resposta)
    s = robo.candles_fechados("BTCBRL", agora)
    assert list(s) == [10.0, 11.0]


def test_formatacao_em_reais():
    assert robo.brl(1234567.891) == "R$ 1.234.567,89"


def test_descobre_para_quem_mandar_no_telegram(monkeypatch):
    enviados = []
    monkeypatch.setenv("TELEGRAM_TOKEN", "000:teste")
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.setattr(robo, "_chat", {"id": None})
    monkeypatch.setattr(robo, "_get_json", lambda url: {"result": [
        {"message": {"chat": {"id": 42, "type": "private"}, "text": "oi"}}]})
    monkeypatch.setattr(robo.urllib.request, "urlopen",
                        lambda url, dados=None, timeout=0: enviados.append((url, dados)) or _Resp())
    robo.telegram("teste")
    assert b"chat_id=42" in enviados[0][1]


class _Resp:
    def read(self):
        return b"{}"


def test_se_o_telegram_falha_a_operacao_fica_salva_e_as_boas_vindas_repetem():
    estado, candles, preco = mercado(subida_e_queda())

    def falha(texto):
        raise RuntimeError("sem internet")

    estado["i"] = 100
    agora = dt.datetime(2024, 4, 10, 0, 7, tzinfo=dt.timezone.utc)
    with pytest.raises(RuntimeError):
        robo.rodar(agora, candles, preco, falha)
    assert robo.carregar_estado()["moedas"]["BTC"]["ultimo_candle"] is not None
    msgs = []
    estado["i"] = 101
    robo.rodar(agora + dt.timedelta(days=1), candles, preco, msgs.append)
    assert "ligado" in msgs[0]
    assert robo.carregar_estado()["boas_vindas_enviadas"]


def test_sem_telegram_configurado_as_boas_vindas_ficam_para_depois(monkeypatch):
    monkeypatch.delenv("TELEGRAM_TOKEN", raising=False)
    estado, candles, preco = mercado(subida_e_queda())
    estado["i"] = 100
    agora = dt.datetime(2024, 4, 10, 0, 7, tzinfo=dt.timezone.utc)
    robo.rodar(agora, candles, preco, robo.telegram)
    assert not robo.carregar_estado().get("boas_vindas_enviadas")
    msgs = []
    estado["i"] = 101
    robo.rodar(agora + dt.timedelta(days=1), candles, preco, msgs.append)
    assert "ligado" in msgs[0]
