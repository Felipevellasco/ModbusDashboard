# Interface gráfica (camada de apresentação)

Interface Kivy do supervisório do compressor / sistema pneumático, seguindo a ISA-101
(base cinza neutra, cor só para anormalidade, estado sempre com texto).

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

- A Application chama `ui.update(dados)`, `ui.set_connection(estado, ambiente, ip, porta)` e
  `ui.log_event(texto)` — de qualquer thread.
- `update` recebe valores **já escalados** com as chaves da planilha sem o `co.`
  (`pressao`, `fit02`, `encoder`...). Também aceita `list[RegisterReading]`.
- Válvulas: `xv1`..`xv6` com `True = ABERTA` (a polaridade do CLP é tratada na Application).
- A Application também envia `auto_state`, `partidas`, `p_min`, `p_max` e (opcional) `t_min_restante`.
- A interface chama na Application: `connect`, `disconnect`, `select_driver`, `start_compressor`,
  `stop_compressor`, `reset_driver`, `set_ramps`, `set_inverter_freq`, `set_valve`, `set_auto`,
  `set_pressure_limits`, `reset_start_counter`, `query_history`.

`demo.py` (FakeApplication) é uma implementação de referência desse contrato.

## Pontos a confirmar na bancada

- Polaridade das válvulas: a aba "Compressor" diz Aberta = 0, a aba "Compressor_2" diz Aberta = 1.
- FIT-02 e FIT-03: as duas abas trocam qual vazão é do ramo da XV-1. A tela segue a foto do
  supervisório original (FIT-02 no ramo da XV-1). Confirmar abrindo só a XV-1.
- FV-01 (válvula proporcional) está oculta (`SHOW_FV01 = False` em `tags.py`), porque o enunciado
  manda não mostrar item com defeito.
- Escala da pressão (0–10 kgf/cm²) e limites padrão (5–7) estão em `tags.py`.
