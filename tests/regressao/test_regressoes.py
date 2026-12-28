"""Testes de regressão — um teste por erro registrado em TAREFAS.md.

Regra: todo erro reportado ganha um ID (BUG-NNN) no TAREFAS.md e um teste
aqui com o mesmo ID no nome, reproduzindo o cenário (de preferência com a
página real capturada da ONU em tests/fixtures/capturas/). O erro só é
considerado corrigido quando o teste passa.
"""

from onu_dns_bot import parsers, service
from onu_dns_bot.client import HuaweiONUClient
from onu_dns_bot.exceptions import LoginIPRejected
from tests.conftest import HOST, FakeONU, fixture


def test_bug_001_token_com_bom_utf8(rsps, profile, creds, session):
    """GetRandCount.asp devolve o token com BOM (\\ufeff); enviar com BOM falha o login."""
    onu = FakeONU(rsps, profile, valid=("user1", "senha1"), token_body="﻿  tok-x \r\n").install()
    client = HuaweiONUClient(HOST, profile, schemes=("http",), session=session)
    client.detect_scheme()
    client.login(creds[0])
    assert onu.login_attempts[0]["x.X_HW_Token"] == "tok-x"


def test_bug_002_ips_com_escape_hexadecimal(profile):
    """Firmwares escrevem 8\\x2e8\\x2e8\\x2e8; sem decodificar, nenhum IP é reconhecido."""
    assert parsers.split_dns(r"8\x2e8\x2e8\x2e8\x2c1\x2e1\x2e1\x2e1") == ["8.8.8.8", "1.1.1.1"]
    assert parsers.parse_lan_dns(fixture("lan_dns_manual.html"), profile) == ["8.8.8.8", "8.8.4.4"]


def test_bug_003_nunca_gravar_dns_vazio(rsps, profile, creds, session):
    """Se a WAN não informar DNS, o robô não pode apagar o DNS da LAN."""
    onu = FakeONU(rsps, profile).install()
    rsps.replace("GET", f"http://{HOST}{profile.wan_status_path}",
                 body=fixture("wan_list.html").replace("177\\x2e10\\x2e0\\x2e53\\x2c177\\x2e10\\x2e0\\x2e54", ""))
    res = service.process_host(HOST, creds, profile, apply=True, session=session, schemes=("http",))
    assert res.status == service.FALHA_PARSE
    assert onu.set_calls == []
    assert onu.logout_calls == 1


def test_bug_004_logout_sempre_executado_apos_erro(rsps, profile, creds, session):
    """Sessão admin presa bloqueia o técnico/robô seguinte; logout é obrigatório."""
    onu = FakeONU(rsps, profile).install()
    rsps.replace("GET", f"http://{HOST}{profile.lan_dns_page_path}", body="<html>quebrada</html>")
    res = service.process_host(HOST, creds, profile, apply=True, session=session, schemes=("http",))
    assert res.status == service.FALHA_PARSE
    assert onu.logout_calls == 1


def test_bug_005_cookie_de_sessao_duplicado(rsps, profile, creds, session):
    """O cookie inicial 'Cookie=body:...' e o 'Cookie=sid=...' da ONU ficavam duplicados
    no jar (domínios diferentes) -> CookieConflictError / sid não enviado."""
    FakeONU(rsps, profile, valid=("user1", "senha1")).install()
    client = HuaweiONUClient(HOST, profile, schemes=("http",), session=session)
    client.detect_scheme()
    client.login(creds[0])
    cookies = [c for c in session.cookies if c.name == "Cookie"]
    assert len(cookies) == 1
    assert cookies[0].value.startswith("sid=")


def test_bug_006_token_falso_de_ramo_js_inativo():
    """HG8145V5/BRAZILVERO: no index.asp o hwonttoken só existe dentro de
    document.write() de ramos que não executam (tdeModeFlag/SLT/VIETTEL).
    O parser pegava esse valor como token válido."""
    from tests.conftest import real

    assert parsers.extract_page_token(real("index.html")) is None
    # input real (fora de <script>) continua sendo lido
    html = real("index.html") + '<input type="hidden" name="onttoken" id="hwonttoken" value="real123">'
    assert parsers.extract_page_token(html) == "real123"


# ------------------------------------------------------------------ BUG-007
def _pagina_login(fail_stat="0", login_times="0", lock_left="0"):
    from tests.conftest import real

    return (real("login.html")
            .replace("var FailStat ='0';", f"var FailStat ='{fail_stat}';")
            .replace("var LoginTimes = '0';", f"var LoginTimes = '{login_times}';")
            .replace("var LockLeftTime = '0';", f"var LockLeftTime = '{lock_left}';"))


def test_bug_007_falha_de_login_informa_o_motivo(rsps, profile, creds, session):
    """186.250.39.30 (HG8145V5): log só dizia 'credencial recusada' 3x, sem motivo
    nem índice da credencial. Agora lê LoginTimes da página de login."""
    FakeONU(rsps, profile, valid=("x", "y"), fail_html=_pagina_login(login_times="1")).install()
    client = HuaweiONUClient(HOST, profile, schemes=("http",), session=session)
    client.detect_scheme()
    try:
        client.login(creds[0])
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
    assert "usuário/senha incorretos" in msg and "erro 1 de 3" in msg
    assert "LoginTimes = '1'" in client.last_login_html


def test_bug_007_ip_de_origem_recusado_para_na_primeira(rsps, profile, creds, session):
    """FailStat=2 ('Your IP address cannot be used for a login'): trocar senha não
    resolve, e insistir só gasta tentativas. Para na 1ª e vira IP_RECUSADO."""
    onu = FakeONU(rsps, profile, valid=("x", "y"), fail_html=_pagina_login(fail_stat="2")).install()
    res = service.process_host(HOST, creds, profile, session=session, schemes=("http",),
                               sleep=lambda s: None)
    assert res.status == service.IP_RECUSADO
    assert len(onu.login_attempts) == 1


def test_bug_007_bloqueio_detectado_na_pagina_apos_falha(rsps, profile, creds, session):
    """login.cgi não traz LockLeftTime; o bloqueio só aparece na página de login."""
    FakeONU(rsps, profile, valid=("x", "y"),
            fail_html="<script>window.location='/';</script>").install()
    rsps.replace("GET", f"http://{HOST}/", body=_pagina_login(login_times="3", lock_left="58"))
    client = HuaweiONUClient(HOST, profile, schemes=("http",), session=session)
    client.scheme = "http"
    import pytest
    from onu_dns_bot.exceptions import LoginLocked
    with pytest.raises(LoginLocked) as exc:
        client.login(creds[0])
    assert exc.value.seconds == 58


def test_bug_007_pausa_entre_credenciais(rsps, profile, creds, session):
    """3 tentativas em ~1s disparavam a proteção da ONU; agora há pausa entre elas."""
    esperas = []
    FakeONU(rsps, profile).install()  # válida = 3ª credencial
    client = HuaweiONUClient(HOST, profile, schemes=("http",), session=session)
    client.detect_scheme()
    assert client.login_any(creds, sleep=esperas.append, pause=2.0) == 2
    assert esperas == [2.0, 2.0]


# ------------------------------------------------------------------ BUG-008
def test_bug_008_login_ok_mesmo_sem_cookie_sid(rsps, creds, session):
    """HG8145V5 (186.250.39.30): o login funcionou no navegador com o MESMO formulário
    do robô. O robô exigia um cookie 'Cookie=sid=...' para considerar sucesso; se o
    firmware usa outro nome de cookie, o login certo era tratado como recusado.
    No perfil Vero o sucesso é decidido pela home logada (tem 'Logout')."""
    from tests.conftest import real
    from onu_dns_bot.profiles import get_profile

    vero = get_profile("hg8145v5_vero")
    base = f"https://{HOST}:80"
    onu = FakeONU(rsps, vero, valid=("user1", "senha1"), base=base, home_html=real("index.html"))

    def login_outro_cookie(req, _orig=onu._login):
        status, headers, body = _orig(req)
        if "Set-Cookie" in headers:
            headers = {"Set-Cookie": "SessionID_R3=xyz; path=/; HttpOnly"}
        return status, headers, body

    onu._login = login_outro_cookie
    onu.install()
    client = HuaweiONUClient(HOST, vero, session=session, login_method="http")
    client.detect_scheme()
    assert client.login_any(creds, sleep=lambda s: None) == 0


def test_bug_008_cookie_sid_sem_home_logada_e_falha(rsps, creds, session):
    """Sem sessão, o /index.asp da HG8145V5 devolve um redirecionamento curto (não a
    tela de login). Cookie presente + home sem 'Logout' não pode contar como login."""
    from tests.conftest import real
    from onu_dns_bot.exceptions import LoginFailed
    from onu_dns_bot.profiles import get_profile
    import pytest

    vero = get_profile("hg8145v5_vero")
    base = f"https://{HOST}:80"
    FakeONU(rsps, vero, valid=("user1", "senha1"), base=base,
            home_html="<script>top.location.replace('/');</script>").install()
    client = HuaweiONUClient(HOST, vero, session=session, login_method="http")
    client.detect_scheme()
    with pytest.raises(LoginFailed):
        client.login(creds[0])


# ------------------------------------------------------------------ BUG-009
def test_bug_009_lockleftime_sem_3_erros_nao_e_bloqueio():
    """186.250.39.30: 1 erro só e o robô disse 'bloqueado, aguardando 59s'. A página
    traz LockLeftTime > 0 mesmo com LoginTimes=1; o JS só bloqueia com 3 erros."""
    from onu_dns_bot.profiles import get_profile

    vero = get_profile("hg8145v5_vero")
    assert parsers.parse_lock_seconds(_pagina_login(login_times="1", lock_left="59"), vero) == 0
    assert parsers.parse_lock_seconds(_pagina_login(login_times="3", lock_left="59"), vero) == 59
    assert parsers.parse_lock_seconds(_pagina_login(fail_stat="1"), vero) == 60


# ------------------------------------------------------------------ BUG-011
def test_bug_011_timeout_do_chromium_vira_falha_conexao(rsps, creds, session, monkeypatch):
    """Piloto: 'TimeoutError: Page.goto' do Playwright aparecia como ERRO com traceback."""
    from tests.conftest import real
    from onu_dns_bot import browser_login
    from onu_dns_bot.exceptions import ConnectionFailed
    from onu_dns_bot.profiles import get_profile

    vero = get_profile("hg8145v5_vero")
    FakeONU(rsps, vero, base=f"https://{HOST}:80", home_html=real("index.html")).install()

    def lento(*a, **k):
        raise ConnectionFailed("Chromium: tela de login não carregou em 20s")

    monkeypatch.setattr(browser_login, "chromium_login", lento)
    res = service.process_host(HOST, creds, vero, session=session, sleep=lambda s: None)
    assert res.status == service.FALHA_CONEXAO
    assert "não carregou" in res.mensagem


# ------------------------------------------------------------------ BUG-013
class _ErroNavegando(Exception):
    """Imita playwright.Error 'page is navigating and changing the content'."""


class _PaginaNavegando:
    def __init__(self, falhas):
        self.falhas = falhas

    def content(self):
        if self.falhas:
            self.falhas -= 1
            raise _ErroNavegando("Page.content: Unable to retrieve content because the page is navigating")
        return "<html>Logout</html>"


def test_bug_013_conteudo_durante_navegacao_nao_derruba(monkeypatch):
    """Lote 04/12: 100.127.1.193 e 100.127.27.199 viraram ERRO com 'Page.content: ...
    page is navigating'. O conteúdo agora é lido com novas tentativas."""
    from onu_dns_bot import browser_login

    monkeypatch.setattr("time.sleep", lambda s: None)
    assert browser_login._safe_content(_PaginaNavegando(3), _ErroNavegando) == "<html>Logout</html>"
    assert browser_login._safe_content(_PaginaNavegando(99), _ErroNavegando, tentativas=3) == ""


# ------------------------------------------------------------------ BUG-014
def test_bug_014_falha_ao_aplicar_explica_e_salva_tela(rsps, creds, session, monkeypatch, tmp_path):
    """Lote 04/12: 5 ONUs com 'a página não enviou o formulário', sem motivo. Agora a
    mensagem traz o aviso da página (AlertEx) e o HTML + print ficam em logs/falhas."""
    from tests.conftest import real
    from onu_dns_bot import browser_login, client as client_mod
    from onu_dns_bot.browser_login import BrowserApplyResult
    from onu_dns_bot.profiles import get_profile

    vero = get_profile("hg8145v5_vero")
    onu = FakeONU(rsps, vero, valid=("user1", "senha1"), base=f"https://{HOST}:80",
                  home_html=real("index.html")).install()

    def login(base_url, *a, **k):
        onu.logged = True
        return browser_login.BrowserLoginResult(True, real("index.html"), base_url, "UA",
                                                [{"name": "Cookie", "value": "sid=1", "path": "/"}])

    def aplicar(*a, **k):
        return BrowserApplyResult(False, "ONU não enviou o formulário: a página avisou: Pool inválido",
                                  "<html>tela dhcp</html>", b"\x89PNG-teste")

    monkeypatch.setattr(browser_login, "chromium_login", login)
    monkeypatch.setattr(browser_login, "chromium_set_lan_dns", aplicar)
    monkeypatch.setattr(client_mod, "DIAG_DIR", tmp_path / "falhas")
    res = service.process_host(HOST, creds, vero, apply=True, session=session, sleep=lambda s: None)
    assert res.status == service.FALHA_APLICAR
    assert "Pool inválido" in res.mensagem and "tela salva em" in res.mensagem
    arquivos = sorted(p.suffix for p in (tmp_path / "falhas").iterdir())
    assert arquivos == [".html", ".png"]
    assert onu.logout_calls == 1


# ------------------------------------------------------------------ BUG-015
def test_bug_015_botao_aplicar_de_outros_firmwares(rsps, creds, session, monkeypatch):
    """Lote 04/12: 7 ONUs (CfgMode COMMON/COMMONEBG) com 'botão Aplicar (#btnApply_ex)
    não encontrado' — nesses firmwares o botão da tela de DHCP é #btnApply."""
    from tests.conftest import real
    from onu_dns_bot import browser_login
    from onu_dns_bot.browser_login import BrowserApplyResult
    from onu_dns_bot.profiles import get_profile

    vero = get_profile("hg8145v5_vero")
    assert "#btnApply_ex" in vero.lan_apply_button and "#btnApply" in vero.lan_apply_button.split(", ")
    onu = FakeONU(rsps, vero, valid=("user1", "senha1"), base=f"https://{HOST}:80",
                  home_html=real("index.html")).install()
    recebido = {}

    def login(base_url, *a, **k):
        onu.logged = True
        return browser_login.BrowserLoginResult(True, real("index.html"), base_url, "UA",
                                                [{"name": "Cookie", "value": "sid=1", "path": "/"}])

    def aplicar(*a, **k):
        recebido.update(k)
        onu.dns_written = True
        return BrowserApplyResult(True, "formulário de DHCP aplicado")

    monkeypatch.setattr(browser_login, "chromium_login", login)
    monkeypatch.setattr(browser_login, "chromium_set_lan_dns", aplicar)
    res = service.process_host(HOST, creds, vero, apply=True, session=session, sleep=lambda s: None)
    assert res.status == service.ALTERADO
    assert recebido["apply_button"] == vero.lan_apply_button


# ------------------------------------------------------------------ BUG-016
def test_bug_016_conexao_recusada_no_chromium_vira_falha_conexao(rsps, creds, session, monkeypatch):
    """Lote 04/12 (Debian): 100.127.4.198 virou ERRO com traceback
    'Page.goto: net::ERR_CONNECTION_REFUSED' — a ONU respondeu à detecção e recusou a
    conexão do Chromium logo depois. Agora é FALHA_CONEXAO com o motivo."""
    from tests.conftest import real
    from onu_dns_bot import browser_login
    from onu_dns_bot.exceptions import ConnectionFailed
    from onu_dns_bot.profiles import get_profile

    erro = "Page.goto: net::ERR_CONNECTION_REFUSED at https://100.127.4.198:80/\nCall log: ..."
    assert browser_login._erro_de_rede(Exception(erro)) == "conexão recusada (net::ERR_CONNECTION_REFUSED)"
    assert browser_login._erro_de_rede(Exception("Page.goto: net::ERR_XYZ")) == "erro de rede (net::ERR_XYZ)"

    vero = get_profile("hg8145v5_vero")
    FakeONU(rsps, vero, base=f"https://{HOST}:80", home_html=real("index.html")).install()

    def recusa(*a, **k):
        raise ConnectionFailed("Chromium: " + browser_login._erro_de_rede(Exception(erro)))

    monkeypatch.setattr(browser_login, "chromium_login", recusa)
    res = service.process_host(HOST, creds, vero, session=session, sleep=lambda s: None)
    assert res.status == service.FALHA_CONEXAO
    assert "conexão recusada" in res.mensagem


# ------------------------------------------------------------------ BUG-017
def test_bug_017_perfil_sem_validacao_nunca_grava(rsps, creds, session):
    """Revisão 28/12: lan_dns_write_validated começava True, então o perfil genérico
    (huawei_padrao) gravava com --aplicar num firmware nunca testado. Agora o padrão é
    False e só o perfil validado em ONU real libera a gravação."""
    from onu_dns_bot.profiles import PROFILES, Profile, get_profile

    assert Profile.__dataclass_fields__["lan_dns_write_validated"].default is False
    generico = get_profile("huawei_padrao")
    assert generico.lan_dns_write_validated is False
    assert [n for n, p in PROFILES.items() if p.lan_dns_write_validated] == ["hg8145v5_vero"]

    onu = FakeONU(rsps, generico).install()
    res = service.process_host(HOST, creds, generico, apply=True, session=session,
                               schemes=("http",), sleep=lambda s: None)
    assert res.status == service.FALHA_APLICAR
    assert "não validada" in res.mensagem
    assert not onu.dns_written


# ------------------------------------------------------------------ BUG-018
def test_bug_018_dns_nao_reconhecido_nao_vira_automatico(profile):
    """Revisão 28/12: split_dns descartava o que não fosse IPv4; um campo com texto
    inesperado virava [] e o serviço tratava a LAN como automática. Agora é ParseError."""
    import pytest
    from onu_dns_bot.exceptions import ParseError
    from onu_dns_bot.profiles import get_profile

    vero = get_profile("hg8145v5_vero")
    args = ['""'] * 20
    for valor in ("dns.vero.com.br", "8.8.8.8,lixo", "999.1.1.1"):
        args[16] = f'"{valor}"'
        html = f"<script>var x = new dhcpmainst({','.join(args)});</script>"
        with pytest.raises(ParseError, match="não reconhecido"):
            parsers.parse_lan_dns(html, vero)
    # vazio e 0.0.0.0 continuam valendo como automático; IPs válidos são lidos
    args[16] = '"0.0.0.0"'
    assert parsers.parse_lan_dns(f"new dhcpmainst({','.join(args)})", vero) == []
    args[16] = r'"8\x2e8\x2e8\x2e8\x2c1.1.1.1"'
    assert parsers.parse_lan_dns(f"new dhcpmainst({','.join(args)})", vero) == ["8.8.8.8", "1.1.1.1"]


# ------------------------------------------------------------------ BUG-019
def test_bug_019_porta_fora_da_faixa_e_ignorada_na_leitura(tmp_path):
    """Revisão 28/12: '10.0.0.1:99999' passava pela leitura e só falhava na conexão."""
    from onu_dns_bot.config import extract_ip, read_targets

    assert extract_ip("10.0.0.1:99999") is None
    assert extract_ip("10.0.0.1:0") is None
    assert extract_ip("10.0.0.1:65535") == "10.0.0.1:65535"
    assert extract_ip("10.0.0.1:080") == "10.0.0.1:80"
    lista = tmp_path / "hosts.txt"
    lista.write_text("10.0.0.1:99999\n10.0.0.2:8443\n", encoding="utf-8")
    rep = read_targets(lista)
    assert [t.host for t in rep.targets] == ["10.0.0.2:8443"]
    assert rep.ignorados == [(1, "10.0.0.1:99999")]


# ------------------------------------------------------------------ BUG-020
def test_bug_020_celula_com_texto_em_volta_do_ip_e_ignorada():
    """Revisão 28/12: extract_ip procurava um IPv4 em qualquer parte do texto, então
    uma célula malformada era aceita. Agora a célula inteira precisa ser o alvo
    (IP, porta opcional e uma observação entre parênteses, formato da planilha SNX)."""
    from onu_dns_bot.config import extract_ip

    assert extract_ip("177.137.57.244(Radius)") == "177.137.57.244"
    assert extract_ip("  177.137.57.244 (Radius) ") == "177.137.57.244"
    for ruim in ("cliente 10.0.0.1", "10.0.0.1 e 10.0.0.2", "10.0.0.1/24", "ver 10.0.0.1(Radius)",
                 "10.0.0.1(a)(b)", "10.0.0.256", "57800012345"):
        assert extract_ip(ruim) is None, ruim


# ------------------------------------------------------------------ BUG-021
def test_bug_021_erro_do_chromium_na_gravacao_vira_falha_aplicar(monkeypatch):
    """Revisão 28/12: na gravação, o launch do Chromium não era tratado e um erro do
    Playwright fora dos pontos previstos caía no genérico (ERRO com traceback)."""
    import pytest
    import playwright.sync_api as sync_api
    from playwright.sync_api import Error as PwError
    from onu_dns_bot import browser_login
    from onu_dns_bot.exceptions import MissingDependency

    fechado = []

    class Browser:
        def new_context(self, **k):
            raise PwError("Target page, context or browser has been closed")

        def close(self):
            fechado.append(True)
            raise PwError("já fechado")

    class Chromium:
        modo = "ok"

        def launch(self, **k):
            if self.modo == "sem_exe":
                raise PwError("BrowserType.launch: Executable doesn't exist at /x/chrome")
            if self.modo == "falha":
                raise PwError("BrowserType.launch: Target crashed\nCall log: ...")
            return Browser()

    chromium = Chromium()

    class Pw:
        def __enter__(self):
            self.chromium = chromium
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(sync_api, "sync_playwright", lambda: Pw())
    res = CHROMIUM_SET_LAN_DNS("https://10.0.0.1:80", "/dhcp2.asp", [], [])
    assert res.ok is False and "erro no Chromium ao aplicar" in res.message
    assert fechado  # o navegador é fechado mesmo com erro, e o erro do close não vaza

    chromium.modo = "sem_exe"
    with pytest.raises(MissingDependency, match="playwright install chromium"):
        CHROMIUM_SET_LAN_DNS("https://10.0.0.1:80", "/dhcp2.asp", [], [])
    chromium.modo = "falha"
    with pytest.raises(MissingDependency, match="Chromium não iniciou: BrowserType.launch: Target crashed$"):
        CHROMIUM_SET_LAN_DNS("https://10.0.0.1:80", "/dhcp2.asp", [], [])
    assert browser_login._lancar_chromium  # helper único usado por login e gravação


# ------------------------------------------------------------------ BUG-022
def test_bug_022_csv_neutraliza_formulas(tmp_path):
    """Revisão 28/12: 'cliente' vem da coluna Login e ia para o CSV sem tratamento;
    '=HYPERLINK(...)' seria executado como fórmula ao abrir no Excel."""
    import csv
    from onu_dns_bot.cli import write_report
    from onu_dns_bot.service import Result

    perigosos = ["=HYPERLINK(\"http://x\")", "+1+1", "-2", "@SOMA(A1)", "\tcmd"]
    results = [Result(host=HOST, cliente=c) for c in perigosos + ["joao.silva", ""]]
    results[0].mensagem = "=1+1"
    out = tmp_path / "r.csv"
    write_report(results, out)
    linhas = list(csv.DictReader(out.open(encoding="utf-8"), delimiter=";"))
    assert [l["cliente"] for l in linhas] == ["'" + c for c in perigosos] + ["joao.silva", ""]
    assert linhas[0]["mensagem"] == "'=1+1"
    assert linhas[0]["host"] == HOST


from onu_dns_bot.browser_login import chromium_set_lan_dns as CHROMIUM_SET_LAN_DNS  # noqa: E402  (antes do autouse)


# ------------------------------------------------------------------ BUG-023
def test_bug_023_notas_em_utf8_com_terminal_cp1252():
    """CI 28/12, Windows: a saída padrão em cp1252 deixava as notas da release ilegíveis em UTF-8."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    script = Path(__file__).resolve().parents[2] / "scripts/release_notes.py"
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}  # simula o terminal do Windows
    r = subprocess.run([sys.executable, str(script), "0.4.5"], capture_output=True, env=env)
    assert r.returncode == 0
    assert "Segurança" in r.stdout.decode("utf-8")  # seção fixa da 0.4.5, com acento
