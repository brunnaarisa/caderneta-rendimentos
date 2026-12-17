# O que o Radar de Oportunidades ensinou

O Radar teve 29 versões entre 09/09 e 16/12/2026. Este documento separa o que
deu errado do que deu certo, e diz o que o novo robô faz diferente por causa de
cada lição.

## O que deu errado

**1. Construímos antes de testar.**
Durante um mês (v1 a v24) fomos somando indicadores: RSI, MACD, Fibonacci,
Bollinger, Kelly, medo e ganância... e "melhorando a acurácia". Quando
finalmente testamos no histórico (v25), essas regras acertavam 26% das vezes e
ganhavam −0,01% por sinal. Foi um mês de trabalho em algo que não funcionava.
→ **Novo robô: primeiro a pesquisa, com critérios de aprovação escritos antes
de ver o resultado. Se reprovar, o robô não é construído.**

**2. Medimos a coisa errada.**
"61% de acerto" e "+16% de retorno médio dos sinais que acertaram" pareciam
ótimos, mas ignoravam as perdas, as taxas e o tamanho dos erros.
→ **Só medimos dinheiro: o patrimônio dia a dia, depois das taxas.**

**3. Comparamos com o adversário errado.**
A tendência ganhou de "só segurar cripto" (+37,6% contra −10,6%), mas no mesmo
período o CDI rendeu algo parecido, sem risco nenhum. E no teste o dinheiro
fora do mercado rendia zero.
→ **O adversário é o CDI líquido.** E como real parado na Binance não rende,
o veredito usa esse cenário realista (caixa a zero). O cenário com o caixa
rendendo CDI aparece só para comparação, para sabermos quanto vale a pena
tirar o dinheiro da corretora entre uma operação e outra.

**4. Teste curto demais.**
O teste do Radar cobria só de março/2024 a outubro/2026.
→ **Testamos de 2018 até hoje: duas grandes quedas (2018 e 2022) e duas
grandes altas.**

**5. Misturamos moedas.**
O gráfico vinha em dólar e o preço em real, o que gerava sinais com "alvo de
R$ 0,54" numa moeda de R$ 3,06.
→ **Tudo é convertido para reais num lugar só (`dados.py`), com teste
automático para isso.**

**6. Dados frágeis.**
A CoinGecko caía (foram necessários três níveis de reserva), e a brapi
liberava só 64 pregões de ações.
→ **Usamos os dados da própria corretora, os mesmos preços em que o robô vai
operar. Começamos só com cripto.**

**7. O app rodava no celular, e as notificações dependiam do Chrome aberto.**
Nove versões foram só para consertar notificações e cache. Hoje mesmo o
celular mostrava uma versão de setembro, e os sinais de dois meses nunca
chegaram.
→ **O robô roda num servidor, uma vez por dia, sem depender do celular. Avisa
pelo Telegram (grátis, chega com o app fechado). SMS é possível como
reforço para avisos importantes, mas é pago (centavos por mensagem).**

**8. Dependia de você executar.**
O sinal chegava às 21h e você precisava abrir a corretora e operar.
→ **O robô executa sozinho, depois de uma fase de simulação.**

**9. Curto prazo demais.**
Atualização a cada 15 segundos, alvo de +2% e stop de −1%: as taxas comiam o
lucro.
→ **Preços diários: poucas operações por mês.**

**10. O teste e o app tinham códigos separados.**
→ **A regra existe num arquivo só (`estrategia.py`), usado pela pesquisa e
pelo robô.**

## O que deu certo (e fica)

1. **Seguir tendência no diário.** Ganhou de "só segurar" nas duas metades do
   teste e cortou a pior queda de −75% para −27%.
2. **Regra simples, com três números**, que dá para explicar e conferir.
3. **Taxas descontadas no teste.**
4. **O critério das duas metades**: uma estratégia só merece confiança se
   ganhar nas duas metades do período, e não só no total.
5. **"Risco até a saída"**: saber quanto se pode perder antes de entrar.
6. **O registro ao vivo**, para comparar o resultado real com o teste.
7. **Desligar o que não funcionava** (v27), mesmo depois de muito trabalho.

## As armadilhas que a pesquisa nova evita

- **Ajustar os números até o passado ficar bonito.** O teste "fora da
  amostra" escolhe os parâmetros de cada ano olhando só os anos anteriores.
- **Depender de uma combinação de sorte.** O teste de robustez mostra 22
  variações da regra; uma regra boa funciona com números parecidos.
- **Comprar no meio de uma alta que já andou.** A simulação só entra em
  sinais novos.
- **Usar preço que ainda não existia.** Decide no fechamento e executa na
  abertura do dia seguinte.

## Etapas

1. **Pesquisa** (`pesquisa.py`) com dados reais. Aprovada só se passar nos
   quatro critérios.
2. **Simulação ao vivo**: o robô roda todo dia com dinheiro fictício e avisa
   pelo Telegram, por 4 semanas.
3. **Dinheiro real, pouco**, com chave da corretora sem permissão de saque,
   limite de perda e um comando para pausar.

## Resultado da pesquisa (16/12/2026): REPROVADA

Relatório completo em [relatorio.md](relatorio.md). A estratégia passou em 3 dos
4 critérios, mas a carteira chegou a cair 56% do pico (o limite era 35%).

O número grande (+39,9% ao ano, de 2018 a 2026) engana por dois motivos:

1. **Quase todo o ganho veio de 2019 a 2021**, a maior euforia da história das
   criptomoedas.
2. **As 8 moedas foram escolhidas com os olhos de hoje.** SOL e DOGE estão na
   lista porque sabemos que deram certo.

Um teste extra, só com BTC e ETH (o que alguém escolheria em 2018), de
01/01/2022 até hoje:

| | acumulado | pior queda |
|---|---:|---:|
| CDI líquido | +70,2% (*) | 0% |
| Só segurar | −37,7% | −71,5% |
| Tendência, caixa parado na Binance | +3,9% | −39,4% |
| Tendência, caixa rendendo CDI (bruto) | +62,8% | −32,2% |

Com as 8 moedas, no mesmo período: tendência com caixa parado +62,2%, contra
+70,2% do CDI líquido.

(*) Na primeira conta saiu +72,0%, porque o IR foi descontado antes de cortar
o período. O certo é +70,2%. A conclusão não muda.

**Conclusão:** nos últimos 5 anos a regra de tendência não ganhou do CDI. Ela
protege muito bem (perde bem menos que "só segurar"), mas não é uma forma de
ganhar mais que a renda fixa. O robô para operar dinheiro real **não será
construído** com esta estratégia.

## Cenários testados (17/12/2026): e se vendesse com +5%?

Só BTC e ETH, de 2018 até hoje, olhando o preço uma vez por dia, com taxas e o
caixa parado sem render (`python -m bot.cenarios`).

| cenário | 2018–hoje | 2022–hoje | com lucro | pior operação | mais longa |
|---|---:|---:|---:|---:|---:|
| CDI líquido | +102,7% | +70,2% | — | — | — |
| Só segurar | +353,7% | −37,7% | — | — | — |
| **Regra atual (tendência)** | **+934,1%** | −1,0% | 42% | −20,8% | 70 dias |
| Compra e vende com +5% | +211,7% | −47,4% | 97% | −69,1% | 1.867 dias |
| Compra e vende com +5% ou −5% | −74,9% | −63,5% | 53% | −46,4% | 45 dias |
| Entra na alta, vende com +5% | +298,3% | −28,9% | 63% | −28,0% | 38 dias |
| Entra na alta, vende com +10% | +333,7% | −5,4% | 51% | −28,0% | 38 dias |
| Entra na alta, vende com +20% | +449,9% | −22,2% | 45% | −25,1% | 44 dias |

**Conclusão:** vender com lucro fixo acerta mais vezes, mas ganha menos e
perde mais. O lucro da tendência vem das poucas altas longas, e o alvo fixo
corta justamente essas. A regra do robô continua a mesma.
