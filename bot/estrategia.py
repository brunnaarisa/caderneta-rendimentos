"""Regra de seguir tendência, em preços diários.

Este é o ÚNICO lugar onde a regra existe. A pesquisa (pesquisa.py) e o robô que
vai operar usam esta mesma função, para que o que foi testado seja exatamente o
que roda de verdade (lição do Radar: o teste e o app tinham códigos separados).
"""
from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class Params:
    entrada: int = 20       # entra quando FECHA acima da máxima dos últimos N dias
    saida: int = 10         # sai quando FECHA abaixo da mínima dos últimos N dias
    rapida: int = 20        # média exponencial rápida (filtro de tendência)
    lenta: int = 50         # média exponencial lenta
    filtro_media: bool = True  # só entra com a média rápida acima da lenta

    def nome(self) -> str:
        f = f" · média {self.rapida}/{self.lenta}" if self.filtro_media else " · sem filtro"
        return f"entra {self.entrada}d · sai {self.saida}d{f}"


# Mesma regra que o Radar usava (v26 a v28), ponto de partida da pesquisa.
RADAR = Params()


def quer_estar_comprado(fechamento: pd.Series, p: Params) -> pd.Series:
    """Para cada dia, diz se a regra quer estar comprada DEPOIS do fechamento daquele dia.

    A decisão usa só preços até o próprio dia; a ordem é executada no dia seguinte.
    """
    anteriores = fechamento.shift(1)
    maxima = anteriores.rolling(p.entrada, min_periods=p.entrada).max()
    minima = anteriores.rolling(p.saida, min_periods=p.saida).min()
    media_r = fechamento.ewm(span=p.rapida, adjust=False).mean()
    media_l = fechamento.ewm(span=p.lenta, adjust=False).mean()
    historico_ok = pd.Series(range(len(fechamento)), index=fechamento.index) >= max(p.lenta, p.entrada)

    entra = (fechamento > maxima) & historico_ok
    if p.filtro_media:
        entra &= media_r > media_l
    sai = fechamento < minima

    comprado, saida = False, []
    for e, s in zip(entra.to_numpy(), sai.to_numpy()):
        if comprado and s:
            comprado = False
        elif not comprado and e:
            comprado = True
        saida.append(comprado)
    return pd.Series(saida, index=fechamento.index)


def nivel_de_saida(fechamento: pd.Series, p: Params) -> float:
    """Preço abaixo do qual a regra manda sair amanhã (mínima dos últimos N fechamentos)."""
    return float(fechamento.iloc[-p.saida:].min())
