# SkyDbValidator

Suíte unificada (Interface Web **Streamlit** + **CLI**) para **atualização de versão**, **diff estrutural de metadados**, **comparação Shadow Replay (Base Antiga vs Base Nova)** e **simulação de sistema de origem** em bancos de dados **Firebird** (2.5, 4.0 e 5.0).

> **Segurança por design:** nenhuma operação se conecta ao `.fdb` original. Toda inspeção, atualização ou simulação cria uma cópia temporária isolada dentro de `temp_dir`, aplicando `gfix -shut full -force 0` + remoção garantida em bloco `finally`.

## Arquitetura

```mermaid
flowchart LR
    UI["Streamlit Web UI (streamlit_app.py)"] --> RUNNER["core/runner.py"]
    CLI["CLI Headless (cli.py)"] --> RUNNER
    RUNNER --> FB["core/firebird.py (Cópias Descartáveis)"]
    RUNNER --> UPD["core/updater.py (XML + CTRLDB + Hooks)"]
    UPD --> XML["core/xml_parser.py"]
    UPD --> DIFF["core/schema_diff.py (RDB$*)"]
    RUNNER --> PLUGINS["systems/base.py (PluginRegistry)"]
    PLUGINS --> FIN["systems/financeiro (Shadow + Simulador)"]
    PLUGINS --> GEN["systems/generic (Checks & Cenários JSON)"]
    RUNNER --> STORE["core/storage.py + core/reports.py (MD / HTML / JSON)"]
```

## Funcionalidades Principais

1. **Atualização de Versão (`core/updater.py`)**
   - Lê a versão atual do banco na tabela `CTRLDB` (`DatabaseLastUpdate`) e scripts pendentes (`SECAO='SCRIPTS'`).
   - Faz parse resiliente de arquivos XML `<DATAPACKET>` (`cp1252` / `utf-8`, SQL multilinha e `SET TERM`).
   - Executa item a item em cópia temporária via `isql -b`, registrando status (`OK`, `IGNORED`, `ERROR`), tempo em ms, SQL completo e stderr.
   - Executa comandos pós-atualização configuráveis (ex.: atualizador de stored procedures/triggers/scripts) usando `{port}`, `{fdb}`, `{fbclient}`, `{client_dir}`.
   - Captura snapshot antes/depois das tabelas de sistema (`RDB$RELATIONS`, `RDB$RELATION_FIELDS`, `RDB$INDICES`, `RDB$PROCEDURES`, `RDB$TRIGGERS`, `RDB$GENERATORS`, `CTRLDB`) e gera **diff estrutural completo**.

2. **Comparador Shadow Replay (`systems/financeiro/shadow_replay.py` e `systems/generic/plugin.py`)**
   - Amostra dados reais representativos na **Base Antiga**, aplica o upgrade na mesma cópia e compara lado a lado o comportamento na **Base Nova**, separando evoluções esperadas de regressões reais.

3. **Simulador de Sistema de Origem (`systems/financeiro/origin_simulator.py`)**
   - Cria duas cópias independentes (**Base Antiga** vs **Base Nova**), insere os mesmos cenários sintéticos completos (encaminhamentos, recibos, orçamentos, depósitos, comprovantes de custas, cancelamentos e fluxos com novos tributos) e compara tabelas gravadas vs saídas de procedures.

4. **Exportação e Histórico (`core/storage.py`, `core/reports.py`)**
   - Salva execuções localmente em `runs/` (ignorado pelo Git) e exporta relatórios prontos para **Redmine (Markdown)**, **HTML autocontido** e **JSON**.

## Instalação e Uso

```powershell
# 1. Instalar dependências
pip install -r requirements.txt

# 2. Copiar configuração de exemplo (nunca commitar config.local.json)
Copy-Item config.example.json config.local.json

# 3. Abrir interface web
streamlit run streamlit_app.py
```

### Exemplos via CLI

```powershell
# Prévia de itens pendentes sem alterar nada
python cli.py inspect --db MINHA_BASE

# Somente atualização de versão + diff estrutural + relatório HTML/MD
python cli.py update --db MINHA_BASE --export-dir .\runs\export

# Suite completa (Update + Shadow Replay + Simulador de Origem)
python cli.py full --db MINHA_BASE --export-dir .\runs\export
```

## Adicionando Novos Sistemas (Plugins)

- **Via JSON (`plugin: "generic"`):** basta adicionar um novo perfil em `config.local.json` (veja `profiles/generic.example.json`) informando `xml_path`, `post_update_command`, `generic_checks` e `generic_scenarios`.
- **Via Python:** crie um pacote em `systems/<meu_sistema>/plugin.py` herdando `SystemPlugin` (`systems/base.py`) e registre-o no `PluginRegistry`.

## Testes Automatizados

```powershell
python -m unittest discover -s tests -v
```
