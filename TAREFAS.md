# Controle de tarefas — onu-dns-bot

Legenda: `[x]` concluída · `[ ]` pendente · `[~]` em andamento

## Status atual

- **Versão:** 0.4.6
- **Suíte de testes:** 124 testes passando (`python -m pytest -q`)
- **Perfil padrão:** `hg8145v5_vero` (HG8145V5, CfgMode `BRAZILVERO`, acesso `https://IP:80`)
- **Validação em ONU real:** 🟡 parcial. Login (Chromium) e leitura do DNS da WAN/LAN validados com a 186.250.39.30. Gravação via Chromium validada ponta a ponta só contra ONU simulada: falta 1 teste em ONU real (T-103).

## Tarefas executadas

| ID | Data | Tarefa | Status |
|---|---|---|---|
| T-001 | 2026-11-30 | Estrutura do projeto (pacote, CLI, requirements, pyproject) | [x] |
| T-002 | 2026-11-30 | Detecção HTTP → HTTPS com certificado autoassinado | [x] |
| T-003 | 2026-11-30 | Login com até 3 credenciais em ordem + tratamento de bloqueio (`LockLeftTime`) | [x] |
| T-004 | 2026-11-30 | Leitura do DNS da WAN de internet conectada (ignora TR-069/VoIP) | [x] |
| T-005 | 2026-11-30 | Leitura do DNS da LAN/DHCP (manual × automático) | [x] |
| T-006 | 2026-11-30 | Alteração do DNS da LAN para os da WAN + releitura de confirmação | [x] |
| T-007 | 2026-11-30 | Dry-run como padrão; `--aplicar` para gravar | [x] |
| T-008 | 2026-11-30 | Execução paralela, relatório CSV e log sem senhas | [x] |
| T-009 | 2026-11-30 | Logout garantido (`finally`) | [x] |
| T-010 | 2026-11-30 | Comando `capturar` para gerar fixtures a partir de ONUs reais | [x] |
| T-011 | 2026-11-30 | Testes unitários, de fluxo (ONU simulada) e de regressão | [x] |
| T-012 | 2026-11-30 | Acesso `https://IP:80` (porta configurável, `IP:porta` por host) + TLS legado (cifras/renegociação antigas) | [x] |
| T-013 | 2026-11-30 | Perfil `hg8145v5_vero` validado com login/index reais: idioma `english`, senha base64, token `GetRandCount.asp` | [x] |
| T-014 | 2026-11-30 | Reconhece se é Huawei e o modelo (`ProductName`) antes do login → status `NAO_HUAWEI`, sem gastar credencial | [x] |
| T-015 | 2026-11-30 | Leitura da planilha `.xlsx` (colunas `IP` e `Login`), limpeza de `(Radius)`, descarte de vazios/inválidos/duplicados | [x] |
| T-016 | 2026-11-30 | Relatório com `cliente` e `modelo`; `--limite N` para piloto; progresso a cada 100 ONUs | [x] |
| T-017 | 2026-11-30 | `capturar` também salva `/frame.asp` (URLs dos menus) e `waninfo.asp`; anonimiza SSIDs | [x] |
| T-018 | 2026-12-01 | Login via Chromium (Playwright) no perfil Vero; leitura de WAN (`WanPPP`) e LAN (`dhcpmainst`, MainDNS/DNSServers) validada com páginas reais; escrita mapeada para `set.cgi?z=...` + `z.X_HW_DNSList` e bloqueada até a T-103 | [x] |
| T-019 | 2026-12-01 | Gravação do DNS da LAN pelo Chromium: preenche `dnsMainPri`/`dnsMainSec` na tela `dhcp2.asp` e clica em Aplicar (`btnApply_ex`), reaproveitando a sessão; releitura por HTTP confirma. Validado com Chrome real contra ONU simulada (dry-run → SERA_ALTERADO; aplicar → ALTERADO; 2ª execução → OK_JA_CORRETO) | [x] |
| T-020 | 2026-12-01 | Instalador para outros PCs: `dist\onu-dns-bot-0.3.0-instalador.zip` (`instalar.bat`/`.ps1`: Python 3.10+ ou winget, `.venv`, wheel, Chromium, `.env` do modelo, comando `onu-dns-bot.bat`, atalho de terminal; atualização mantém `.env`/logs/relatórios; `desinstalar.bat`). `--version`, `ONU_BOT_ENV`. Fontes em `instalador\`, gerador `gerar_instalador.ps1` | [x] |
| T-021 | 2026-12-04 | DHCP Relay: lê `l2relayenable` (arg 5 do `dhcpmainst`) e, ao limpar o DNS, marca **Enable DHCP Relay** no mesmo Aplicar (Chromium: checkbox `#dhcpL2relay`; HTTP: `z.X_HW_DHCPL2RelayEnable=1`); releitura exige Relay marcado; dry-run avisa; `OK_AUTOMATICO` não é alterado (só anotado); relatório com `relay_antes`/`relay_depois`. Validado com Chrome real contra ONU simulada | [x] |
| T-023 | 2026-12-28 | Revisão de segurança e robustez (v0.4.5): gravação bloqueada por padrão em perfil não validado (BUG-017); DNS da LAN não reconhecido vira `FALHA_PARSE` (BUG-018); alvos com porta inválida ou texto em volta do IP são ignorados na leitura (BUG-019/020); erro do Chromium na gravação vira `FALHA_APLICAR` ou motivo claro (BUG-021); CSV neutraliza fórmulas (BUG-022); validação das opções da CLI (T-114); planilha sempre fechada (T-115). Formato da planilha SNX conferido: os 15.225 IPs continuam aceitos | [x] |
| T-024 | 2026-12-28 | T-116: `--aplicar` com perfil sem gravação validada é recusado antes do lote (código 2, sem ler credenciais nem abrir ONU); `--perfil -h` mostra os perfis validados. T-117: o resumo do terminal avisa quantas ONUs deram `FALHA_PARSE` por DNS em formato não reconhecido. Manual: procedimento para liberar firmware novo | [x] |
| T-025 | 2026-12-28 | T-118: tag e release automáticas, como no noc-toolkit. `ci.yml` roda os testes no Ubuntu (Python 3.10–3.14) e no Windows (3.14) a cada push; com o CI verde no `main`, `release.yml` lê a versão, gera `.whl`, instalador `.zip` e `SHA256SUMS` (`scripts/build_release.sh`), cria a tag `vX.Y.Z` e a release com as notas do `CHANGELOG.md`. Versão já publicada com instalador = nada a fazer | [x] |
| T-026 | 2026-12-28 | Autor Lucas José Bernardi (link https://carreira.bernardi.inf.br/) no README (seção *Autor e licença*) e no `pyproject.toml` (`authors`, `[project.urls]`); licença **todos os direitos reservados** em `LICENSE`, vinculada no pacote (`license = "LicenseRef-Proprietary"`, `license-files`) e incluída no instalador e no `.whl` | [x] |
| T-022 | 2026-12-04 | T-113 concluída: DHCP Relay desmarcado é **sempre** corrigido, mesmo com o DNS já vazio (`decide()` → `marcar_relay`; dry-run `SERA_ALTERADO`, aplicar `ALTERADO` "DHCP Relay marcado (DNS já estava em automático)"). `OK_AUTOMATICO` = DNS vazio **e** Relay marcado. Validado com Chrome real contra ONU simulada | [x] |

## Próximas tarefas

| ID | Tarefa | Prioridade |
|---|---|---|
| T-101 | ~~Validar caminhos de WAN e DHCP~~ → concluída na 186.250.39.30 (WAN `wan_list.asp`/`WanPPP`; LAN `dhcp2.asp`/`dhcpmainst`). Falta confirmar o `set.cgi` (ver T-103) | Alta |
| T-102 | Converter as capturas em fixtures (`tests/fixtures/<modelo>_<firmware>/`) e criar testes de parse por modelo | Alta |
| T-103 | ~~1º `--aplicar` em ONU real~~ → gravação pelo Chromium funcionou (BUG-012 corrigido depois). Repetir na mesma ONU para confirmar que os campos ficam vazios | Alta |
| T-104 | Verificar se algum firmware usa senha com hash (SHA256/PBKDF2) em vez de base64 e criar `password_encoding` específico | Média |
| T-105 | ~~Limite de tentativas~~ → HG8145V5: **3 erros = bloqueio de 60s** (`errloginlockNum='3'`, `LockTime='60'`). Falta confirmar se o contador `LoginTimes` persiste entre sessões | Média |
| T-108 | Identificar quais IPs da planilha não são Huawei (coluna Vendor vazia) a partir do 1º relatório em dry-run | Média |
| T-110 | Confirmar login via Chromium na 186.250.39.30 e medir tempo/memória por ONU para definir `--workers` do lote | Alta |
| T-111 | Testar o instalador em um PC limpo (sem Python) e registrar o tempo de instalação | Média |
| T-112 | Testar a marcação do DHCP Relay em 1 HG8120C real (ex.: a da tela com DNS 186.250.39.2/177.137.56.2) com `--mostrar-navegador` | Alta |
| T-109 | Tratar os 17 IPs `192.168.x` e as 30 linhas sem IP da planilha com o time responsável pelo cadastro | Baixa |
| T-106 | Opção `--retomar` usando o último relatório (pular ONUs já `ALTERADO`/`OK_*`) | Baixa |
| T-107 | Integração da lista de hosts com a fonte oficial (OLT/U2000/NetBox) | Baixa |

## Registro de erros

Cada erro tem um teste em `tests/regressao/test_regressoes.py` com o mesmo ID.

| ID | Data | Modelo / firmware | Sintoma | Causa | Correção | Teste | Status |
|---|---|---|---|---|---|---|---|
| BUG-001 | 2026-11-30 | Preventivo (padrão Huawei) | Login recusado mesmo com senha correta | Token de `GetRandCount.asp` vem com BOM UTF-8 | `clean_token()` remove BOM/espaços | `test_bug_001_token_com_bom_utf8` | Fechado |
| BUG-002 | 2026-11-30 | Preventivo (padrão Huawei) | DNS lido como vazio | IPs codificados como `8\x2e8\x2e8\x2e8` no JS | `decode_js_string()` antes do parse | `test_bug_002_ips_com_escape_hexadecimal` | Fechado |
| BUG-003 | 2026-11-30 | Preventivo | Risco de apagar o DNS da LAN | WAN sem DNS legível | Bloqueia gravação de lista vazia; status `FALHA_PARSE` | `test_bug_003_nunca_gravar_dns_vazio` | Fechado |
| BUG-004 | 2026-11-30 | Preventivo | Sessão admin presa na ONU após erro | Exceção antes do logout | Logout no `finally` | `test_bug_004_logout_sempre_executado_apos_erro` | Fechado |
| BUG-005 | 2026-11-30 | Encontrado nos testes de desenvolvimento | `CookieConflictError` no login; `sid` não enviado | Cookie inicial `Cookie=body:...` criado sem domínio duplicava o `Cookie=sid=...` da ONU | Cookie inicial criado com domínio/path do host | `test_bug_005_cookie_de_sessao_duplicado` | Fechado |
| BUG-006 | 2026-11-30 | HG8145V5 / BRAZILVERO (página real) | Token inválido usado no logout/gravação | No `index.asp` o `hwonttoken` só existe dentro de `document.write()` de ramos JS que não executam; o parser lia esse valor | Ignora conteúdo de `<script>` ao extrair o token | `test_bug_006_token_falso_de_ramo_js_inativo` | Fechado |
| BUG-007 | 2026-12-01 | HG8145V5 / BRAZILVERO (186.250.39.30) | `capturar` falha com `LoginFailed`; log mostra só "credencial 'telecomadmin' recusada" 3x em ~1s, sem motivo | Robô não lia o motivo da recusa (`FailStat`/`LoginTimes`/`LockLeftTime` ficam na página de login, não na resposta do `login.cgi`) e testava as 3 credenciais sem pausa | Lê a página de login após a falha: senha incorreta (erro N de 3), bloqueio → `BLOQUEADO`, `FailStat=2` → novo status `IP_RECUSADO` (para na 1ª tentativa); pausa de 2s entre credenciais; log com nº da credencial; `capturar` salva `login_falha.html` e sai sem traceback | `test_bug_007_*` (4 testes) | Aberto: diagnóstico pronto, causa real depende da próxima execução |
| BUG-008 | 2026-12-01 | HG8145V5 / BRAZILVERO (186.250.39.30) | Credencial #1 confere com a do navegador (login manual OK), mas o robô a trata como recusada | Verificado no navegador: formulário (`UserName`, `PassWord` em base64 padrão, `Language=english`, `x.X_HW_Token`, POST urlencoded) idêntico ao do robô; cookie de sessão é HttpOnly (nome não visível). O robô exigia `Cookie=sid=...` para considerar sucesso; além disso, sem sessão o `/index.asp` devolve redirecionamento curto (não a tela de login) | Perfil Vero decide o sucesso pela home logada (`logged_in_markers=("Logout",)`); login envia `Referer`/`Origin`/`X-Requested-With` como o navegador; `-v` loga HTTP/bytes/nomes de cookie (sem valores) | `test_bug_008_*` (2 testes) | Aberto: confirmar na próxima execução |
| BUG-009 | 2026-12-01 | HG8145V5 / BRAZILVERO (186.250.39.30) | Após 1 único erro o robô disse "bloqueado, aguardando 59s" e depois gastou mais tentativas | A página traz `LockLeftTime` > 0 mesmo com `LoginTimes=1`; o JS da ONU só bloqueia com `LoginTimes >= errloginlockNum` ou `FailStat=1` | `LoginStatus.locked_seconds` aplica a mesma regra do JS; `capturar --credencial N` testa uma credencial só e salva `login_cgi_resposta.html` + `login_cgi_headers.txt` (cookies só por nome) | `test_bug_009_lockleftime_sem_3_erros_nao_e_bloqueio` | Fechado |
| BUG-010 | 2026-12-01 | HG8145V5 / BRAZILVERO (186.250.39.30) | ONU responde "usuário/senha incorretos" para a credencial #1 por HTTP (`login.cgi` 200, 455 bytes, redireciona para `/`, sem cookie de sessão), mas a mesma senha funciona no navegador | Causa exata no protocolo não identificada: formulário, base64, cookie `body:Language:english:id=-1`, `Referer`/`Origin` e tela de login prévia já iguais ao navegador | Login via **Chromium** (Playwright): o robô preenche a tela de login real, o JS da ONU faz o envio, e os cookies/User-Agent da sessão são passados ao cliente HTTP. Padrão no perfil Vero; `--login`, `--mostrar-navegador`, `ONU_BOT_CHROMIUM`. Validado ponta a ponta com Chrome real contra ONU falsa HTTPS (senha errada → "erro N de 3"; certa → logado + logout) | `tests/test_login_chromium.py` (7 testes) | Fechado: login OK na 186.250.39.30 em 2026-12-01 11:15 |
| BUG-011 | 2026-12-01 | HG8145V5 (piloto 200 ONUs, 11:52) | 4 ONUs com status `ERRO` e traceback do Playwright (`Page.goto`/`Page.expect_navigation: Timeout 20000ms exceeded`) | Timeouts do Chromium não eram convertidos em erros do robô | Tela de login que não carrega → `FALHA_CONEXAO`; login sem resposta → `FALHA_LOGIN` com o motivo lido da página; tela de DHCP que não carrega → `FALHA_APLICAR` | `test_bug_011_*` | Fechado |
| BUG-012 | 2026-12-01 | HG8145V5 / BRAZILVERO (1º `--aplicar` real) | Gravação funcionou, mas o robô preencheu os DNS da WAN (10.10.10.10 / 10.10.11.11) nos campos do DHCP; o correto é deixá-los vazios para a ONU usar o DNS da WAN | Regra de negócio errada: copiava o DNS da WAN para a LAN | `decide()` passa a ter só `automatico`/`limpar`; qualquer DNS manual (inclusive igual ao da WAN) é apagado; confirmação exige campos vazios na releitura; `OK_JA_CORRETO` não é mais gerado; limpeza só se a WAN tiver DNS. Validado com Chrome real contra ONU simulada (`z.X_HW_DNSList=''`) | `test_dns_manual_igual_ao_da_wan_tambem_e_limpo`, `test_aplicar_limpa_dns_manual_e_confirma` | Fechado |
| BUG-013 | 2026-12-04 | HG8145V5/HG8120C (lote 04/12, 100.127.1.193 e 100.127.27.199) | `ERRO` com traceback `Page.content: Unable to retrieve content because the page is navigating`; a ONU abria normalmente no navegador | Login lento (vários workers/ONU lenta): a espera pela navegação do login estourava e o robô lia a página no meio da navegação | Envio do login espera só o início da resposta (`commit`) e depois consulta a página até a home ou a tela de erro; `_safe_content` repete a leitura durante navegação; tempo do Chromium no login passa a 30 s | `test_bug_013_conteudo_durante_navegacao_nao_derruba` | Fechado |
| BUG-014 | 2026-12-04 | HG8145V5/HG8120C (lote 04/12: 100.127.1.207, 21.88, 5.95, 24.146, 4.58) | `FALHA_APLICAR` "a página não enviou o formulário", sem motivo | 1) as validações da tela usam `AlertEx` (aviso dentro da página, sem diálogo do navegador), então o motivo não era capturado; 2) o envio era confirmado pelo evento `load` da página seguinte, que pode demorar mesmo com o formulário enviado | Captura `AlertEx`/`alert` e mostra o aviso na mensagem; confirma o envio pelo POST do `set.cgi`; confere se o botão Aplicar existe/está habilitado; salva HTML + print em `logs/falhas/`. Validado com Chrome real contra ONU simulada | `test_bug_014_falha_ao_aplicar_explica_e_salva_tela` | Fechado: o diagnóstico mostrou a causa (BUG-015) |
| BUG-015 | 2026-12-04 | Firmwares CfgMode `COMMON`/`COMMONEBG` (100.127.1.193, 1.207, 27.199, 21.88, 5.95, 24.146, 4.58) | `FALHA_APLICAR` "botão Aplicar (#btnApply_ex) não encontrado"; print mostra a tela normal com o botão Apply | Nesses firmwares o botão da tela de DHCP é `#btnApply` (na HG8145V5 BRAZILVERO é `#btnApply_ex`); o restante da tela (dnsMainPri/Sec, dhcpL2relay, set.cgi com `z.X_HW_DNSList`/`z.X_HW_DHCPL2RelayEnable`) é igual | Novo campo do perfil `lan_apply_button = "#btnApply_ex, #btnApply"` (usa o que existir na tela). Validado com Chrome real contra ONU simulada com `#btnApply` | `test_bug_015_botao_aplicar_de_outros_firmwares` | Fechado: confirmado no lote de 04/12 (7 ONUs) |
| BUG-016 | 2026-12-04 | HG8145V5 (lote no Debian, 100.127.4.198) | `ERRO` com traceback `Page.goto: net::ERR_CONNECTION_REFUSED`: a ONU respondeu à detecção (HTTP) e recusou a conexão do Chromium logo depois | Erros de rede do Chromium (`net::ERR_*`) no carregamento da tela não eram tratados (só o tempo esgotado era) | Login: `net::ERR_*` → `ConnectionFailed` (`FALHA_CONEXAO` com o motivo em português, ex.: "conexão recusada"); tela de DHCP: `FALHA_APLICAR`. Validado com Chrome real em porta fechada | `test_bug_016_conexao_recusada_no_chromium_vira_falha_conexao` | Fechado |
| BUG-017 | 2026-12-28 | Revisão de código | `--aplicar` liberava gravação no perfil genérico `huawei_padrao`, nunca validado em ONU real | `lan_dns_write_validated` começava `True` para todo perfil | Padrão `False`; só `hg8145v5_vero` declara `True`. Perfil sem validação termina em `FALHA_APLICAR` sem alterar nada | `test_bug_017_perfil_sem_validacao_nunca_grava` | Fechado |
| BUG-018 | 2026-12-28 | Revisão de código | DNS da LAN com texto inesperado (ex.: nome, formato novo) seria lido como `[]` e tratado como automático | `split_dns` descartava trechos que não fossem IPv4 | `split_dns_strict` na LAN: trecho não reconhecido gera `ParseError` (`FALHA_PARSE`); vazio e `0.0.0.0` seguem como automático | `test_bug_018_dns_nao_reconhecido_nao_vira_automatico` | Fechado |
| BUG-019 | 2026-12-28 | Revisão de código | `10.0.0.1:99999` passava pela leitura e só falhava na conexão | Regex de alvo aceitava qualquer porta de até 5 dígitos | Porta validada em 1–65535 na leitura; fora disso a linha é ignorada e vai para o log | `test_bug_019_porta_fora_da_faixa_e_ignorada_na_leitura` | Fechado |
| BUG-020 | 2026-12-28 | Revisão de código | Célula malformada (ex.: `cliente 10.0.0.1`, dois IPs) era aceita porque continha um IP no meio | `extract_ip` usava `search` em qualquer parte do texto | A célula inteira precisa ser o alvo: IP, porta opcional e uma observação entre parênteses | `test_bug_020_celula_com_texto_em_volta_do_ip_e_ignorada` | Fechado |
| BUG-021 | 2026-12-28 | Revisão de código | Falha ao iniciar o Chromium na gravação, ou erro do Playwright fora dos pontos previstos, caía em `ERRO` com traceback | Só o login tratava o `launch`; a gravação não tinha captura geral de `PlaywrightError` | `_lancar_chromium` compartilhado (motivo claro em `MissingDependency`); erro do Playwright na gravação → `FALHA_APLICAR`; navegador fechado mesmo com erro | `test_bug_021_erro_do_chromium_na_gravacao_vira_falha_aplicar` | Fechado |
| BUG-022 | 2026-12-28 | Revisão de código | Login da planilha começando com `=`, `+`, `-` ou `@` viraria fórmula ao abrir o CSV no Excel | Valores escritos no CSV sem neutralização | Todo campo do CSV que começa com esses caracteres (ou tab/CR) recebe `'` na frente | `test_bug_022_csv_neutraliza_formulas` | Fechado |
| BUG-023 | 2026-12-28 | CI no Windows (Python 3.14) | `test_t118_notas_da_versao_e_versao_inexistente` falhou com `UnicodeDecodeError`: as notas da release saíam ilegíveis | No Windows a saída padrão do Python é cp1252; as notas têm acentos e eram lidas como UTF-8 | `release_notes.py` grava a saída sempre em UTF-8 | `test_bug_023_notas_em_utf8_com_terminal_cp1252` | Fechado |

### Modelo para novos erros

```
| BUG-NNN | AAAA-MM-DD | <modelo> / <firmware> | <o que aconteceu, status no relatório> | <causa raiz> | <o que mudou> | test_bug_NNN_<resumo> | Aberto |
```

## Histórico de execuções em produção

| Data | Lote (qtd ONUs) | Modo | ALTERADO | OK_* | Falhas | Relatório | Observações |
|---|---|---|---|---|---|---|---|
| — | — | — | — | — | — | — | Nenhuma execução real ainda |
