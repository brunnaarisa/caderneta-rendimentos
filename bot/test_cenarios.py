"""Testes do laboratório de cenários com dados inventados."""
import numpy as np
import pandas as pd
import pytest

from bot.cenarios import CENARIOS, Cenario, relatorio_cenarios, simular_cenario
from bot.pesquisa import CUSTO
from bot.test_pesquisa import serie


def test_vende_quando_fecha_5_por_cento_acima():
    p = [100.0] * 100 + [101.0, 103.0, 106.0, 106.0, 106.0]
    df = serie(p)
    pat, ops = simular_cenario({"X": df}, Cenario("t", entrada="sempre", alvo=0.05), inicio="2018-01-01")
    primeira = ops[0]
    # comprou a 100 na abertura de 01/01/2018, o fechamento de 106 disparou a venda, vendeu na abertura seguinte (106)
    assert primeira[0] == pytest.approx(106 / 100 * (1 - CUSTO) ** 2 - 1)


def test_sem_limite_de_perda_fica_preso_na_queda():
    p = [100.0] * 100 + [100.0 * 0.99 ** k for k in range(1, 200)]
    pat, ops = simular_cenario({"X": serie(p)}, Cenario("t", entrada="sempre", alvo=0.05), inicio="2018-01-01")
    assert len(ops) == 1 and ops[0][0] < -0.5  # nunca chegou aos +5%: segue comprado, perdendo


def test_com_limite_de_perda_sai_na_queda():
    p = [100.0] * 100 + [100.0 * 0.99 ** k for k in range(1, 200)]
    pat, ops = simular_cenario({"X": serie(p)}, Cenario("t", entrada="sempre", alvo=0.05, stop=0.05),
                               inicio="2018-01-01")
    assert all(r > -0.08 for r, _ in ops)


def test_relatorio_roda_com_todos_os_cenarios():
    rng = np.random.default_rng(5)
    precos = {n: serie(list(100 * np.exp(np.cumsum(rng.normal(0.0005, 0.04, 2000))))) for n in ["BTC", "ETH"]}
    cdi = pd.Series(0.0004, index=pd.date_range("2017-01-01", "2024-12-31", freq="B"))
    texto = relatorio_cenarios(precos, cdi)
    for c in CENARIOS:
        assert c.nome in texto
    assert "De 2022 até hoje" in texto and "nan%" not in texto
