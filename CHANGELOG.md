# Changelog

Mudanças relevantes do onu-dns-bot. Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

**Publicar uma versão:** suba a versão em `pyproject.toml` e `onu_dns_bot/__init__.py`, escreva a seção
`## [X.Y.Z]` abaixo e faça push no `main`. Com o CI verde, o workflow `release.yml` cria a tag `vX.Y.Z`
e a release com o instalador, o `.whl` e o `SHA256SUMS`. A seção da versão vira a descrição da release.

---

## [0.4.6] - 2026-12-28

### Adicionado
- Autoria de [Lucas José Bernardi](https://carreira.bernardi.inf.br/) no README e nos metadados do pacote.
- Licença: todos os direitos reservados (arquivo `LICENSE`, também incluído no instalador e no `.whl`).

---

## [0.4.5] - 2026-12-28

### Segurança
- Gravação bloqueada por padrão: só o perfil `hg8145v5_vero`, validado em ONU real, grava. Com `--aplicar`
  e outro perfil, o comando é recusado antes de abrir qualquer ONU (BUG-017, T-116).
- DNS da LAN com valor não reconhecido vira `FALHA_PARSE` em vez de ser tratado como automático (BUG-018).
  O resumo do terminal avisa quantas ONUs caíram nisso (T-117).
- Relatório CSV neutraliza valores que o Excel abriria como fórmula (`=`, `+`, `-`, `@`) (BUG-022).

### Corrigido
- Alvo com porta fora de 1–65535 ou com texto em volta do IP é ignorado na leitura da lista (BUG-019, BUG-020).
- Falha do Chromium na gravação vira `FALHA_APLICAR` ou motivo claro, não `ERRO` (BUG-021).
- Planilha fechada mesmo com cabeçalho errado ou vazia (T-115).

### Alterado
- A CLI valida `--workers` (1–50), `--timeout` (1–300), `--limite`, `--porta` e `--esquemas` (T-114).
- Tag e release automáticas a cada versão, com CI no Ubuntu (Python 3.10–3.14) e no Windows.

---

## [0.4.4] - 2026-12-04

### Corrigido
- Conexão recusada pelo Chromium (`net::ERR_CONNECTION_REFUSED`) vira `FALHA_CONEXAO` com o motivo (BUG-016).

---

## [0.4.3] - 2026-12-04

### Corrigido
- Aceita o botão Aplicar `#btnApply` dos firmwares CfgMode COMMON/COMMONEBG (BUG-015).

---

## [0.4.2] - 2026-12-04

### Corrigido
- Login lento não gera mais `ERRO` por leitura da página durante a navegação (BUG-013).
- Falha ao aplicar explica o aviso da página e salva HTML e print em `logs/falhas/` (BUG-014).

---

## [0.4.1] - 2026-12-04

### Alterado
- "Enable DHCP Relay" desmarcado é sempre corrigido, mesmo com o DNS já em automático (T-113).

---

## [0.4.0] - 2026-12-04

### Adicionado
- Marca "Enable DHCP Relay" ao limpar o DNS da LAN; relatório com `relay_antes` e `relay_depois` (T-021).

---

## [0.3.0] - 2026-12-01

### Adicionado
- Primeira versão publicada: login e gravação pelo Chromium, DNS da LAN deixado vazio para a ONU usar o DNS
  da WAN, dry-run como padrão, relatório CSV e instalador Windows.
