# huawei-onu-change-dns-bot

Robô em Python que acessa ONUs Huawei (GPON/FTTH) pela interface web e **apaga o DNS
manual do servidor DHCP da LAN**, para que a ONU entregue aos clientes o DNS recebido
na WAN de internet. Feito para correção em massa pelo NOC.

- **Login e gravação pelo Chromium (Playwright):** o robô preenche a tela da própria ONU
  e deixa o JavaScript dela enviar; validado na **HG8145V5 (CfgMode BRAZILVERO)**, cujo
  login por HTTP puro é recusado.
- **DHCP Relay:** sempre que **Enable DHCP Relay** estiver desmarcado, o robô o marca
  (junto com a limpeza do DNS, ou sozinho se o DNS já estiver vazio) e confirma na releitura.
- **Seguro por padrão:** dry-run sem `--aplicar`; só limpa a LAN se a WAN tiver DNS;
  releitura confirma a alteração; logout sempre; senhas nunca vão para log/relatório.
- **Lote:** lê a planilha `.xlsx` (coluna `IP`) ou `.txt`, roda em paralelo
  (`--workers`) e gera relatório CSV por ONU (`OK_AUTOMATICO`, `SERA_ALTERADO`,
  `ALTERADO`, `FALHA_LOGIN`, `BLOQUEADO`, `IP_RECUSADO`...).
- **Diagnóstico:** `capturar` salva as páginas reais de uma ONU e o motivo de falhas de
  login (senha incorreta, bloqueio de 3 erros/60 s, IP de origem recusado).
- **Instalador Windows:** `instalador\instalar.bat` (Python + `.venv` + Chromium +
  atalho); ZIP pronto nas *Releases*.
- **Testes:** 124 testes (pytest) com ONU simulada, sem rede e sem Chromium reais; um
  teste de regressão por bug registrado no `TAREFAS.md`.

Documentação: [`MANUAL_DE_OPERACAO.txt`](MANUAL_DE_OPERACAO.txt) (todos os comandos e
opções), [`TAREFAS.md`](TAREFAS.md) (tarefas, bugs e histórico) e
[`CONTEXTO_PROJETO_CLAUDE.md`](CONTEXTO_PROJETO_CLAUDE.md) (decisões técnicas).

> O pacote Python se chama `onu-dns-bot` (comando `python -m onu_dns_bot` ou
> `onu-dns-bot` quando instalado pelo instalador).

Robô em Python que acessa ONUs Huawei pela interface web (HTTP/HTTPS), faz login testando até 3 combinações de credenciais, lê o DNS do servidor DHCP da LAN e, se houver DNS definido manualmente, **apaga os campos** para que a ONU entregue aos clientes o DNS recebido na conexão WAN de internet.

## Fluxo por ONU

1. Conecta (perfil Vero: `https://IP:80`), confirma pela tela de login que é Huawei e lê o modelo. Se não for Huawei, marca `NAO_HUAWEI` e não tenta login.
2. Login (perfil Vero: pelo Chromium; outros: token em `/asp/GetRandCount.asp` → `POST /login.cgi`). Tenta as credenciais em ordem; se a ONU bloquear (3 erros), espera e tenta de novo uma vez.
3. Lê o DNS da WAN `INTERNET` com status `Connected`.
4. Lê o DNS configurado na LAN (DHCP server).
5. Decide:
   - LAN vazio e DHCP Relay marcado → `OK_AUTOMATICO` (estado desejado: a ONU repassa o DNS da WAN)
   - LAN vazio e DHCP Relay desmarcado → `SERA_ALTERADO` (dry-run) ou marca o Relay e confirma (`ALTERADO`)
   - LAN com qualquer DNS manual (mesmo igual ao da WAN) → `SERA_ALTERADO` (dry-run) ou apaga os campos **e marca "Enable DHCP Relay" se estiver desmarcado**, relê e confirma (`ALTERADO`)
6. Faz logout sempre, mesmo quando dá erro.

Só limpa o DNS da LAN se a WAN de internet tiver DNS: se não conseguir ler o DNS da WAN (ou ele estiver vazio), a ONU fica sem alteração (`FALHA_PARSE`).

## Instalação

**Imutável:** use o instalador `dist\onu-dns-bot-<versão>-instalador.zip` (extraia e rode `instalar.bat`; detalhes no `LEIA-ME_INSTALACAO.txt` e no `MANUAL_DE_OPERACAO.txt`, seção 2). Para gerar um novo: `powershell -ExecutionPolicy Bypass -File instalador\gerar_instalador.ps1`.

**Desenvolvimento (pasta do projeto):**

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env          # preencha as 3 credenciais
python -m playwright install chromium   # login via navegador (perfil Vero)
```

### Login via Chromium

No perfil `hg8145v5_vero` o login é feito abrindo o **Chromium** (Playwright): o robô
preenche usuário/senha na tela de login da própria ONU, deixa o JavaScript dela fazer o
envio e depois reaproveita os cookies da sessão para ler/gravar o DNS por HTTP. Motivo:
nessa ONU o login por HTTP puro é recusado mesmo com a senha correta (BUG-010).

- `--login http|chromium` força um método (padrão: o do perfil).
- `--mostrar-navegador` abre o Chromium visível, para acompanhar o login.
- `ONU_BOT_CHROMIUM=<caminho do executável>` (no `.env` ou no ambiente) usa um
  Chromium/Chrome já instalado em vez do baixado pelo Playwright.
- **Gravação do DNS (`--aplicar`) também pelo Chromium:** com a sessão já aberta, o robô
  abre a tela de DHCP da ONU (`dhcp2.asp`), preenche *DNS primário/secundário*
  (`dnsMainPri`/`dnsMainSec`), **apaga os dois campos** e clica em **Aplicar** — quem monta e
  envia o `set.cgi` é o JavaScript da própria ONU. Depois o robô relê a página por HTTP
  e só marca `ALTERADO` se os campos estiverem vazios. Alertas da página são
  registrados e cancelados (nunca confirmados às cegas) e viram `FALHA_APLICAR`.
- Cada login abre um Chromium em modo headless (~100–200 MB de RAM por worker):
  em lote, prefira `--workers 5` a 10.

Lista de ONUs: a planilha `.xlsx` de clientes (colunas `IP` e `Login`) ou um `.txt` com um IP por linha. IPs como `177.137.57.244(Radius)` são limpos automaticamente; linhas sem IP válido vão para o log.

## Uso

```bash
# 1) Capturar páginas reais de uma ONU de cada modelo/firmware (obrigatório antes do 1º uso)
python -m onu_dns_bot capturar --host 10.0.0.1

# 2) Piloto em dry-run (não altera nada)
python -m onu_dns_bot executar --hosts Lista_de_clientes_SNX_v1.xlsx --limite 20

# 3) Base inteira em dry-run
python -m onu_dns_bot executar --hosts Lista_de_clientes_SNX_v1.xlsx --workers 20

# 4) Aplicar
python -m onu_dns_bot executar --hosts Lista_de_clientes_SNX_v1.xlsx --aplicar --workers 10
```

Opções globais: `--env`, `--perfil` (padrão `hg8145v5_vero`), `--porta`, `--esquemas`, `--timeout`, `--logs`, `-v`, `--login`, `--mostrar-navegador`.
Opções do `capturar`: `--host`, `--destino`, `--credencial N` (testa só uma credencial).
Opções do `executar`: `--coluna-ip`, `--coluna-cliente`, `--limite`, `--workers`, `--aplicar`, `--saida`.
Uma porta diferente para um host específico pode ser informada como `IP:porta` na lista.
O relatório sai em `relatorios/relatorio_AAAAMMDD_HHMMSS.csv` (separador `;`) e o log em `logs/onu_dns_bot.log`. Senhas não aparecem em nenhum dos dois: o relatório só mostra o índice da credencial (1–3).

## Suporte a modelos/firmwares

O que muda de um firmware para outro (caminhos, campos, padrões de parse) fica em `onu_dns_bot/profiles.py`. - `hg8145v5_vero` (padrão): HG8145V5 com CfgMode `BRAZILVERO`, `https://IP:80`, idioma `english`. Login validado com páginas reais. As telas de WAN e DHCP ainda estão pendentes (veja `TAREFAS.md`).
- `huawei_padrao`: HTTP/HTTPS nas portas padrão, para outros modelos.

Atenção: a HG8145V5 **bloqueia o login por 60s após 3 erros**. Coloque primeiro no `.env` a credencial mais comum do parque.
Para dar suporte a um modelo novo, crie outro perfil e use `--perfil`.

## Testes

```bash
python -m pytest -q
```

- `tests/test_*.py`: testes unitários e de fluxo, com uma ONU simulada (`tests/conftest.py::FakeONU`, sem rede).
- `tests/regressao/`: um teste por erro registrado em `TAREFAS.md` (`test_bug_NNN_*`).

## Como reportar um erro

1. Rode com `-v` e guarde o trecho do log + a linha do relatório.
2. Capture as páginas da ONU afetada (`capturar`), **revise e anonimize** (usuário/senha PPPoE, MAC, serial).
3. Registre em `TAREFAS.md` → *Registro de erros* com o próximo `BUG-NNN`.
4. Crie `test_bug_NNN_...` em `tests/regressao/` reproduzindo o problema, de preferência com a página capturada. Ele tem que falhar antes da correção.
5. Corrija e só feche o BUG quando a suíte inteira passar.

## Autor e licença

Desenvolvido por [Lucas José Bernardi](https://carreira.bernardi.inf.br/).

© 2026 Lucas José Bernardi. Todos os direitos reservados: uso, cópia, alteração ou distribuição só com
autorização prévia e por escrito do autor. Termos completos em [LICENSE](LICENSE).
