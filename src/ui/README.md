# Interface gráfica (camada de apresentação)

Interface Kivy do supervisório do compressor / sistema pneumático, seguindo a ISA-101
(base neutra, cor forte só para anormalidade, estado sempre com texto).
Dois temas (aba Conexão): CLARO, o padrão, para ambiente iluminado e projetor, e ESCURO
(estilo Darkly) para pouca luz. As cores ficam em `theme.py`.

## Telas

| Tela | Conteúdo |
| --- | --- |
| Operação | Sinóptico (CP-01, TQ-01, PIT-01, FIT-02, FIT-03, XV-1..XV-6), barra de pressão com Pmín/Pmáx, comando x retorno do compressor, controle automático por histerese, contador de partidas, mini tendência e lista de eventos |
| Compressor (detalhe) | Tipo de partida, ligar/desligar/reset, rampas, frequência do inversor, temperaturas e grandezas elétricas |
| Tendências | Pressão com faixa de operação e sombreado de compressor ligado + gráfico selecionável; janela de 1 a 30 min |
| Histórico | Consulta por variável e intervalo (gráfico, tabela, mín/média/máx) |
| Conexão | Ambiente CLP/Simulador, IP, porta, scan time, estado da comunicação |

## Como testar sem CLP (modo demonstração)

Na pasta raiz do repositório:

```
pip install kivy
python -m src.ui.demo
```

Atalhos no modo demo: **F8** congela as leituras (dados desatualizados), **F9** força o
pressostato (pressão alta), **F10** faz o compressor não responder aos comandos.
Conectar no ambiente "CLP" no modo demo dá FALHA de propósito.

## Contrato com a Application

O contrato completo está em `interface.py`. Resumo:

- A Application chama **só** `ui.update(estado)`, de qualquer thread, onde `estado` é um
  `PlantState` (dataclass em `state.py`), dividido em grupos: `conexao`, `processo`, `motor`,
  `rede`, `acionamento`, `valvulas`, `controle` e `eventos`.
- Os campos têm os nomes da planilha sem o `co.` (`pressao`, `fit02`, `encoder`...) e valores
  **já escalados**. `None` = não disponível.
- Válvulas: `xv1`..`xv6` com `True = ABERTA` (a polaridade do CLP é tratada na Application).
- Crie um `PlantState` novo a cada scan (ele é imutável). Em Python o objeto é passado por
  referência (não há cópia), e a imutabilidade garante que a tela nunca leia dado pela metade.
- Com a conexão diferente de `CONECTADO`, a tela mantém os últimos valores marcados com "?".
- A interface chama na Application: `connect`, `disconnect`, `select_driver`, `start_compressor`,
  `stop_compressor`, `reset_driver`, `set_ramps`, `set_inverter_freq`, `set_valve`, `set_auto`,
  `set_pressure_limits`, `reset_start_counter`, `query_history`.

`demo.py` (FakeApplication) é uma implementação de referência desse contrato.

## Pontos a alinhar com o grupo

- Unidade da pressão: a tela usa kgf/cm² (como o supervisório original e a planilha);
  a tabela de histórico do planejamento cita bar (`pressure_tank`). 1 kgf/cm² ≈ 0,981 bar.
- `query_history(tag, ...)` usa os nomes da planilha (`pressao`, `tensao_rs`...); o
  PersistenceService precisa traduzir para as colunas do banco (`pressure_tank`, `v_rs`...)
  ou o grupo adota os mesmos nomes.

## Pontos a confirmar na bancada

- Polaridade das válvulas: a aba "Compressor" diz Aberta = 0, a aba "Compressor_2" diz Aberta = 1.
- FIT-02 e FIT-03: as duas abas trocam qual vazão é do ramo da XV-1. A tela segue a foto do
  supervisório original (FIT-02 no ramo da XV-1). Confirmar abrindo só a XV-1.
- Itens com defeito (XV-1 e FV-01, a válvula proporcional) aparecem em cinza tracejado com
  "FORA DE OPERAÇÃO"; ao clicar, a tela avisa e não envia comando (`OUT_OF_SERVICE` em `tags.py`).
  O enunciado diz que itens com defeito "não devem aparecer": para escondê-los de vez,
  mova os nomes para `UNAVAILABLE`.
- Escala da pressão (0–10 kgf/cm²) e limites padrão (5–7) estão em `tags.py`.
