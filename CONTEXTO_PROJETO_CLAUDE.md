# onu-dns-bot — Contexto do projeto (para o Projeto no Claude)

Atualizado em 2026-12-01. Suba este arquivo no conhecimento do Projeto junto com
`README.md`, `MANUAL_DE_OPERACAO.txt` e `TAREFAS.md`.

## Objetivo
Robô em Python que acessa ONUs Huawei da Vero Internet pela interface web e deixa o
**DNS do servidor DHCP da LAN vazio (automático)**, para a ONU entregar aos clientes o
DNS recebido na WAN de internet. Dry-run é o padrão; só grava com `--aplicar`.

## Repositório e pasta de trabalho
- GitHub (privado): https://github.com/ljbernardi/huawei-onu-change-dns-bot — branch `main`,
  release `v0.3.0` com o instalador anexado.
- Pasta oficial no PC (clone Git): `C:\Users\LucasBernardi\ProjetosCodigos\huawei-onu-change-dns-bot`
  (`.env` local, protegido pelo `.gitignore`). A pasta antiga em Downloads está aposentada.
- Fluxo com o Claude: o Claude lê a pasta para pegar mudanças do Lucas, edita e testa numa
  cópia do repositório, faz commit e push; o Lucas roda `git pull` na pasta. O Claude não
  grava direto na pasta (evita conflito no `git pull`) e não pode gravar `.git` nem `.env`.

## Ambiente
- Windows, PowerShell, Python 3.14, Git.
- Dependências: requests, python-dotenv, openpyxl, playwright (Chromium); testes com
  pytest + responses. Suíte atual: **124 testes passando**. Versão **0.4.6**.
- Lista de ONUs: `Lista_de_clientes_SNX_v1.xlsx` (colunas `IP` e `Login`) ou `.txt`.

## Autor e licença
- Autor: Lucas José Bernardi (https://carreira.bernardi.inf.br/). Licença: todos os direitos
  reservados (`LICENSE`), vinculada no `pyproject.toml` e no README.

## Distribuição
- **Release automática (T-118):** para publicar, subir a versão em `pyproject.toml` e
  `onu_dns_bot/__init__.py` e escrever a seção `## [X.Y.Z]` no `CHANGELOG.md`; no push para o `main`,
  o `ci.yml` testa (Ubuntu 3.10–3.14 e Windows 3.14) e, verde, o `release.yml` cria tag e release com
  `.whl`, instalador `.zip` e `SHA256SUMS`. Ninguém cria tag à mão.
- Instalador Windows: `dist\onu-dns-bot-<versão>-instalador.zip` → `instalar.bat` (instala em
  `%USERPROFILE%\onu-dns-bot`, cria `.venv`, Chromium, `.env`, `onu-dns-bot.bat`, atalho de terminal).
- Fontes do instalador em `instalador\`; gerar novo com `instalador\gerar_instalador.ps1`
  (roda os testes antes). Lançador define `ONU_BOT_ENV` com o `.env` da instalação.

## Arquitetura (pacote `onu_dns_bot/`)
| Arquivo | Papel |
|---|---|
| `cli.py` | Comandos `executar` (lote) e `capturar` (diagnóstico de 1 ONU) |
| `service.py` | Regra de negócio por ONU (`process_host`, `decide`) e status do relatório |
| `client.py` | Cliente HTTP da ONU: detecção, login (http/chromium), leitura WAN/LAN, gravação, logout |
| `browser_login.py` | Chromium via Playwright: `chromium_login` e `chromium_set_lan_dns` |
| `parsers.py` | Funções puras de parse (token, WAN, LAN, status de login/bloqueio) |
| `profiles.py` | Perfis de firmware; padrão `hg8145v5_vero` |
| `config.py` | Credenciais do `.env` (até 3) e leitura da planilha/txt |
| `exceptions.py` | Exceções → status do relatório |

## Perfil `hg8145v5_vero` (validado na ONU 186.250.39.30, HG8145V5, CfgMode BRAZILVERO)
- Acesso `https://IP:80`, certificado autoassinado, TLS legado; idioma `english`.
- Bloqueio: 3 erros de login = 60 s (`errloginlockNum=3`, `LockTime=60`).
  `LockLeftTime > 0` sozinho NÃO é bloqueio (só com `LoginTimes >= 3` ou `FailStat=1`).
  `FailStat=2` = IP de origem recusado.
- **Login pelo Chromium** (login por HTTP puro é recusado com a senha certa — causa exata
  não identificada; formulário, base64, cookie, Referer/Origin já eram iguais ao navegador).
  Depois do login, cookies e User-Agent vão para o cliente HTTP.
- Sucesso do login = home logada contém "Logout" (sem sessão, `/index.asp` devolve um
  redirecionamento curto, não a tela de login).
- WAN: `/html/bbsp/common/wan_list.asp`, `new WanPPP(...)` INTERNET Connected, DNS "pri,sec"
  (na ONU de teste: 10.10.10.10, 10.10.11.11).
- LAN: `/html/bbsp/dhcpservercfg/dhcp2.asp`, `new dhcpmainst(...)`: arg 16 = MainDNS,
  arg 18 = DNSServers; vazio = automático.
- **Gravação pelo Chromium:** apaga `#dnsMainPri` e `#dnsMainSec`, clica `#btnApply_ex`;
  o JS da ONU envia `set.cgi?z=InternetGatewayDevice.LANDevice.1.LANHostConfigManagement`
  com `z.X_HW_DNSList=""`. Releitura por HTTP confirma campos vazios.

## DHCP Relay (T-021)
- `dhcpmainst` arg 5 = `l2relayenable`; checkbox `#dhcpL2relay`; campo `z.X_HW_DHCPL2RelayEnable`
  (mesma tela na HG8145V5 e na HG8120C).
- Relay desmarcado é SEMPRE corrigido (T-113): junto com a limpeza do DNS ou sozinho
  (`decide()` → `marcar_relay`). A releitura exige Relay marcado.

## Regra de decisão (atual)
- LAN vazia e Relay marcado → `OK_AUTOMATICO`; LAN vazia e Relay desmarcado → marca o Relay.
- Qualquer DNS manual (inclusive igual ao da WAN) → `SERA_ALTERADO` (dry-run) ou limpa e
  confirma → `ALTERADO`. `OK_JA_CORRETO` não é mais gerado.
- Só limpa se a WAN tiver DNS (senão `FALHA_PARSE`, nada é alterado).

## Histórico de bugs (detalhes no TAREFAS.md; cada um tem teste de regressão)
- BUG-001..006: preventivos/iniciais (token com BOM, IPs `\x2e`, nunca gravar com WAN sem
  DNS, logout no finally, cookie duplicado, token falso no index).
- BUG-007: falha de login sem motivo → lê FailStat/LoginTimes/LockLeftTime; status `IP_RECUSADO`.
- BUG-008: sucesso do login não pode depender do cookie `sid`.
- BUG-009: falso "bloqueado" com 1 erro.
- BUG-010: login HTTP recusado → login via Chromium (fechado).
- BUG-011: timeouts do Playwright viravam `ERRO` → `FALHA_CONEXAO`/`FALHA_LOGIN`/`FALHA_APLICAR`.
- BUG-012: robô copiava o DNS da WAN para a LAN; regra correta é deixar vazio (fechado).
- BUG-013: `Page.content` durante navegação no login lento virava `ERRO` (fechado).
- BUG-014: gravação falhava sem motivo; agora captura `AlertEx`, confirma envio pelo POST do
  `set.cgi` e salva HTML + print em `logs/falhas/` (fechado).
- BUG-015: firmwares CfgMode COMMON/COMMONEBG usam o botão `#btnApply` (BRAZILVERO: `#btnApply_ex`);
  perfil aceita os dois (`lan_apply_button`).
- BUG-016: `net::ERR_*` do Chromium (ex.: conexão recusada) virava `ERRO`; agora `FALHA_CONEXAO`.
- BUG-017..022 (revisão de 28/12): gravação bloqueada em perfil não validado (`lan_dns_write_validated`
  padrão `False`, só `hg8145v5_vero` libera); DNS da LAN não reconhecido → `FALHA_PARSE`; alvo com
  porta fora de 1–65535 ou texto em volta do IP é ignorado; erro do Chromium na gravação →
  `FALHA_APLICAR`; CSV neutraliza fórmulas. T-114: CLI valida `--workers` (1–50), `--timeout` (1–300),
  `--limite` (>=0), `--porta` (1–65535), `--esquemas` (http/https). T-116: `--aplicar` com perfil
  não validado é recusado antes do lote. T-117: resumo avisa DNS em formato não reconhecido.
- Roda também em Linux (Debian, servidor sem interface gráfica; deploy key SSH só leitura).

## Status e próximos passos
- Login, leitura e gravação validados na ONU real (gravação: 1ª execução com a regra antiga
  funcionou; repetir com a regra nova na mesma ONU para confirmar campos vazios).
- Piloto dry-run de 200 ONUs (11:52): 129 FALHA_CONEXAO (95 timeout — IPs 100.127.x.x,
  verificar rota/ACL), 53 OK_AUTOMATICO, 10 SERA_ALTERADO, 4 OK_JA_CORRETO (agora seriam
  SERA_ALTERADO), 4 ERRO (BUG-011, corrigido).
- Validar modelos diferentes antes do lote: HG8120C (tela de DHCP pode ter outros campos),
  EG8120L.
- Lote recomendado com `--workers 5` (cada ONU abre um Chromium).
- Pendências: `.gitignore` incluir `tests/fixtures/capturas/`, `logs/`, `relatorios/`, `.env`;
  avaliar voltar ao login por HTTP puro (mais leve) investigando com captura de rede.

## Convenções do projeto
- Todo erro encontrado ganha um ID `BUG-NNN` no `TAREFAS.md` e um teste em
  `tests/regressao/test_regressoes.py` com o mesmo ID.
- Testes nunca abrem rede real nem o Chromium real (fixtures `sem_chromium_real`, `FakeONU`).
- Nunca registrar senhas em log/relatório; capturas de ONU contêm dados de cliente e não
  são versionadas.
- Respostas ao Lucas: português, diretas, em etapas, com sugestões de melhoria ao final.
