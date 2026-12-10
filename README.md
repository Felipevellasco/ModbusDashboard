# ModbusDashboard

Sistema supervisório desenvolvido em Python com interface gráfica (`KivyMD`) para monitoramento em tempo real, controle automático por histerese e registro histórico de operação de um compressor de ar industrial.

> **Documentação completa e diagramas de arquitetura:** [felipevellasco.github.io/ModbusDashboard](https://felipevellasco.github.io/ModbusDashboard)

## Sumário

- [TL;DR](#tldr)
- [Visão geral e arquitetura](#visão-geral-e-arquitetura)
- [Organização](#organização)
- [Instalação e configuração](#instalação-e-configuração)
- [Executando o código](#executando-o-código)
- [Créditos](#créditos)

## TL;DR

Para instalar as dependências:

```bash
python -m venv .venv

source ./.venv/bin/activate # Linux
.\.venv\Scripts\activate # Windows

pip install -e .
```

Para abrir a interface gráfica principal ou o modo de demonstração:

```bash
gui  # inicia o aplicativo supervisório
demo # inicia a interface de demonstração
```

## Visão geral e arquitetura

A aplicação realiza a aquisição cíclica (1 Hz) de variáveis analógicas e digitais via rede industrial, gerencia os estados operacionais do compressor (`DISABLED`, `OFF`, `ON` e `FAULT`) e persiste tanto eventos discretos quanto séries temporais em banco de dados local.

- **Interface Gráfica:** `KivyMD` (padrão MVVM com `KivyUI`)
- **Comunicação Industrial:** `Modbus TCP` (`pymodbus` / `pyModbusTCP`)
- **Controle:** Máquina de estados com atuação automática por histerese de pressão ($P_{\min}$ / $P_{\max}$)
- **Persistência:** `SQLite` (modo WAL) via `SQLAlchemy`

Para visualizar os diagramas de camadas, diagrama de classes, máquina de estados e modelagem das tabelas (`Measurement` e `Operation`), acesse a [documentação técnica no GitHub Pages](https://felipevellasco.github.io/ModbusDashboard).

## Organização

O repositório está estruturado com o pacote principal em `src/` e configuração de build via `pyproject.toml`:

```text
/
├── compressor_data.db
├── docs/                    # Documentação feita com Quarto (GitHub Pages)
│   ├── _quarto.yml
│   ├── architecture.qmd
│   └── index.qmd
├── LICENSE
├── pyproject.toml           # Dados do projeto
├── README.md
├── src/                     # Código fonte da aplicação
│   ├── __init__.py
│   ├── application/         # Aplicação principal (mediador)
│   │   ├── __init__.py
│   │   └── app.py
│   ├── communications/      # Drivers para comunicação em ModbusTCP
│   │   ├── __init__.py
│   │   ├── equipment.py
│   │   └── transport.py
│   ├── db/                  # Base de dados
│   │   ├── __init__.py
│   │   ├── db_config.py
│   │   ├── models.py
│   │   └── persistence.py
│   ├── domain/              # Modelos usados no código
│   │   ├── __init__.py
│   │   └── models.py
│   ├── main.py              # Ponto de entrada do projeto
│   ├── simulador/
│   │   ├── __init__.py
│   │   └── simulador_compressor.py
│   └── ui/                  # Código da interface gráfica
│       ├── __init__.py
│       ├── app.py
│       ├── demo.py
│       ├── interface.py
│       ├── pneumatica.kv
│       ├── README.md
│       ├── state.py
│       ├── tags.py
│       ├── theme.py
│       └── widgets.py
└── test_db.py

```

## Instalação e configuração

Para executar o projeto, é necessário instalar as dependências listadas em `pyproject.toml` (Python 3.10+). Você pode utilizar o `uv` ou o `pip` padrão:

```bash
# Utilizando o UV
uv venv
uv pip install -e .
```

```bash
# Utilizando o Python padrão
python -m venv .venv

## Para Linux ou MacOS (Bash)
source ./.venv/bin/activate
## Para Windows (PowerShell ou CMD)
.\.venv\Scripts\activate

pip install -e .
```

Adicionalmente, caso utilize o `direnv` para ativação automática do ambiente virtual ao entrar no diretório do projeto, execute:

```bash
cat .envrc # Inspeção do script

direnv allow
```

## Executando o código

Após a instalação, dois comandos ficam disponíveis no ambiente virtual através do `pyproject.toml`:

```bash
gui  # Executa o sistema supervisório completo
demo # Executa a versão de demonstração da interface gráfica
```

### Conexão com a planta

Por padrão, os parâmetros de rede do compressor do laboratório da UFJF são:

- **IP:** `10.15.30.182`
- **Porta:** `502`

## Créditos

Desenvolvido para a disciplina de Informática Industrial da UFJF por:

- **Felipe Vellasco** - `vellasco.felipe@estudante.ufjf.br`
- **Bárbara Castro** - `barbara.castro@estudante.ufjf.br`
- **Arthur Lopes** - `arthur.lopes@estudante.ufjf.br`

```[cite: 1, 2, 3, 4]

```
