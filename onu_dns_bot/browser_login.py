"""Login na ONU usando o Chromium real (Playwright).

Usado quando o login por HTTP puro é recusado mas o navegador funciona
(BUG-010, HG8145V5/BRAZILVERO). O Chromium executa o JavaScript da própria
página de login (token, cookie, base64), exatamente como um técnico faria.
Depois do login, os cookies da sessão são devolvidos para o cliente HTTP
continuar o trabalho (WAN, DHCP, logout) sem manter o navegador aberto.

Instalação (uma vez):
    python -m pip install playwright
    python -m playwright install chromium

Para usar um Chromium/Chrome já instalado, defina ONU_BOT_CHROMIUM com o
caminho do executável (ex.: no .env).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field

from .exceptions import ConnectionFailed, MissingDependency

log = logging.getLogger(__name__)


@dataclass
class BrowserLoginResult:
    ok: bool
    html: str                      # página final (home logada ou tela de login com o erro)
    url: str
    user_agent: str = ""
    cookies: list[dict] = field(default_factory=list)


def chromium_login(
    base_url: str,
    user: str,
    password: str,
    logged_in_markers: tuple[str, ...] = ("Logout",),
    timeout: float = 20,
    headless: bool = True,
) -> BrowserLoginResult:
    """Abre a tela de login no Chromium, preenche e envia o formulário."""
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise MissingDependency(
            "login via Chromium precisa do Playwright: "
            "python -m pip install playwright && python -m playwright install chromium"
        ) from None

    ms = int(timeout * 1000)
    with sync_playwright() as pw:
        browser = _lancar_chromium(pw, headless, PlaywrightError)
        try:
            context = browser.new_context(ignore_https_errors=True)
            page = context.new_page()
            page.set_default_timeout(ms)
            # alert()/confirm() da página travariam o robô
            page.on("dialog", lambda d: d.dismiss())

            try:
                page.goto(base_url + "/", wait_until="domcontentloaded")
                page.wait_for_selector("#txt_Username")
            except PlaywrightTimeout:
                raise ConnectionFailed(f"Chromium: tela de login não carregou em {timeout:.0f}s") from None
            except PlaywrightError as exc:
                # BUG-016: net::ERR_CONNECTION_REFUSED/RESET etc. = falha de conexão, não ERRO
                raise ConnectionFailed(f"Chromium: {_erro_de_rede(exc)}") from None
            page.fill("#txt_Username", user)
            page.fill("#txt_Password", password)

            # O botão chama SubmitForm(): pede o token, grava o cookie e envia o form.
            # BUG-013: a navegação pode começar no meio do evaluate ou demorar (ONU lenta,
            # vários workers); nada disso é erro. "commit" só espera a resposta começar.
            try:
                with page.expect_navigation(wait_until="commit", timeout=ms):
                    page.evaluate("SubmitForm()")
            except (PlaywrightTimeout, PlaywrightError) as exc:
                log.debug("Chromium: envio do login sem navegação confirmada (%s)", type(exc).__name__)

            # login.cgi devolve "Waiting..." e redireciona (top.location) para / ou
            # /index.asp. Aguarda a página final: home logada ou tela de login com erro.
            html, ok = _wait_result(page, logged_in_markers, timeout, PlaywrightError, PlaywrightTimeout)

            result = BrowserLoginResult(
                ok=ok,
                html=html,
                url=page.url,
                user_agent=_safe_eval(page, "navigator.userAgent", "", PlaywrightError) if ok else "",
                cookies=context.cookies() if ok else [],
            )
            log.debug("Chromium: login %s, url=%s, cookies=%s",
                      "OK" if ok else "recusado", page.url,
                      sorted(c["name"] for c in result.cookies) or "nenhum")
            return result
        finally:
            browser.close()


def _wait_result(page, markers, timeout, PlaywrightError, PlaywrightTimeout) -> tuple[str, bool]:
    """Consulta a página até ela ser a home logada ou a tela de login com o resultado.

    Os redirecionamentos destroem o contexto JS no meio da leitura; por isso
    tenta de novo em vez de usar um único wait_for_function.
    """
    import time

    deadline = time.monotonic() + timeout
    html = ""
    while time.monotonic() < deadline:
        try:
            page.wait_for_load_state("domcontentloaded", timeout=2000)
            html = page.content()
        except (PlaywrightError, PlaywrightTimeout):
            time.sleep(0.3)
            continue
        if any(m in html for m in markers):
            return html, True
        if "txt_Password" in html and "<title>Waiting...</title>" not in html:
            return html, False
        time.sleep(0.3)
    log.debug("Chromium: tempo esgotado aguardando o resultado do login")
    return html, any(m in html for m in markers)


@dataclass
class BrowserApplyResult:
    ok: bool
    message: str
    html: str = ""
    screenshot: bytes = b""   # tela no momento da falha (diagnóstico)


def chromium_set_lan_dns(
    base_url: str,
    page_path: str,
    dns: list[str],
    cookies: list[dict],
    user_agent: str = "",
    timeout: float = 30,
    headless: bool = True,
    pri_field: str = "#dnsMainPri",
    sec_field: str = "#dnsMainSec",
    apply_button: str = "#btnApply_ex, #btnApply",
    relay_field: str = "",
) -> BrowserApplyResult:
    """Grava o DNS da LAN pela tela de DHCP da própria ONU, como um técnico faria.

    Reaproveita a sessão já aberta (cookies), preenche DNS primário/secundário
    (lista vazia = apaga os dois campos) e clica em Aplicar: quem monta e envia o set.cgi é o JavaScript da ONU.
    A confirmação final (releitura do DNS) fica com quem chamou.
    relay_field: seletor do checkbox 'Enable DHCP Relay'; se informado, ele é marcado
    antes do Aplicar (se não existir ou estiver bloqueado, nada é aplicado).
    """
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeout
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise MissingDependency(
            "gravação via Chromium precisa do Playwright: "
            "python -m pip install playwright && python -m playwright install chromium"
        ) from None

    ms = int(timeout * 1000)
    dialogs: list[str] = []
    with sync_playwright() as pw:
        browser = _lancar_chromium(pw, headless, PlaywrightError)  # BUG-021
        try:
            ctx_kwargs = {"ignore_https_errors": True}
            if user_agent:
                ctx_kwargs["user_agent"] = user_agent
            context = browser.new_context(**ctx_kwargs)
            context.add_cookies([
                {"name": c["name"], "value": c["value"], "url": base_url + (c.get("path") or "/")}
                for c in cookies
            ])
            page = context.new_page()
            page.set_default_timeout(ms)

            def on_dialog(d):  # alert/confirm da página: registra e cancela (nunca confirma às cegas)
                dialogs.append(d.message)
                d.dismiss()

            page.on("dialog", on_dialog)

            try:
                page.goto(base_url + page_path, wait_until="load")
            except PlaywrightTimeout:
                return BrowserApplyResult(False, f"tela de DHCP não carregou em {timeout:.0f}s")
            except PlaywrightError as exc:
                return BrowserApplyResult(False, f"tela de DHCP não abriu: {_erro_de_rede(exc)}")
            if page.locator("#txt_Password").count():
                return BrowserApplyResult(False, "sessão não aceita: a ONU mostrou a tela de login")
            try:
                page.wait_for_selector(pri_field, state="attached")
            except PlaywrightTimeout:
                return _falha(page, f"campo {pri_field} não encontrado na tela de DHCP", PlaywrightError)
            if page.locator(pri_field).is_disabled():
                return _falha(page, "campo de DNS desabilitado para este usuário na ONU", PlaywrightError)

            relay_msg = ""
            if relay_field:
                relay = page.locator(f"input{relay_field}")
                if not relay.count():
                    relay = page.locator(relay_field)
                if not relay.count():
                    return _falha(page, "checkbox 'Enable DHCP Relay' não encontrado; nada foi aplicado",
                                  PlaywrightError)
                relay = relay.first
                if relay.is_disabled():
                    return _falha(page, "checkbox 'Enable DHCP Relay' bloqueado para este usuário; "
                                  "nada foi aplicado", PlaywrightError)
                if not relay.is_checked():
                    relay.check()
                    relay_msg = "; DHCP Relay marcado"
                else:
                    relay_msg = "; DHCP Relay já estava marcado"

            # Lista vazia = apagar os dois campos (DNS automático, usa o da WAN).
            page.fill(pri_field, dns[0] if dns else "")
            page.fill(sec_field, dns[1] if len(dns) > 1 else "")

            # BUG-014: as validações da página usam AlertEx (aviso dentro da página, sem
            # diálogo do navegador); registra as mensagens para dizer POR QUE não enviou.
            _safe_eval(page, _CAPTURA_ALERTAS, None, PlaywrightError)
            botao = page.locator(apply_button)
            if not botao.count():
                return _falha(page, f"botão Aplicar ({apply_button}) não encontrado", PlaywrightError)
            if botao.first.is_disabled():
                return _falha(page, "botão Aplicar desabilitado na tela de DHCP", PlaywrightError)

            # Confirma o ENVIO pelo POST do set.cgi, sem depender do evento "load" da
            # página seguinte (que pode demorar); a releitura por HTTP confirma o resultado.
            try:
                with page.expect_request(lambda r: r.method == "POST" and "set.cgi" in r.url, timeout=ms):
                    botao.first.click()
            except PlaywrightTimeout:
                avisos = dialogs + (_safe_eval(page, "window.__onuBotAvisos || []", [], PlaywrightError) or [])
                motivo = "; ".join(dict.fromkeys(a.strip() for a in avisos if a and a.strip()))
                return _falha(page, "ONU não enviou o formulário: "
                              + (f"a página avisou: {motivo}" if motivo else "nenhum aviso na página"),
                              PlaywrightError)
            except PlaywrightError as exc:
                return _falha(page, f"erro no Chromium ao aplicar: {exc}", PlaywrightError)
            try:
                page.wait_for_load_state("load", timeout=ms)
            except (PlaywrightTimeout, PlaywrightError):
                log.debug("Chromium: set.cgi enviado; página de retorno ainda carregando")

            html = _safe_content(page, PlaywrightError)
            log.debug("Chromium: Aplicar enviado, url=%s, alertas=%s", page.url, dialogs or "nenhum")
            # O formulário foi enviado; a releitura do DNS (feita por quem chamou) confirma.
            extra = f" (alertas: {'; '.join(dialogs)})" if dialogs else ""
            return BrowserApplyResult(True, "formulário de DHCP aplicado" + relay_msg + extra, html)
        except PlaywrightError as exc:  # BUG-021: falha do Chromium em qualquer etapa vira FALHA_APLICAR
            return BrowserApplyResult(False, f"erro no Chromium ao aplicar: {_erro_de_rede(exc)}")
        finally:
            try:
                browser.close()
            except PlaywrightError:
                pass


def _lancar_chromium(pw, headless: bool, PlaywrightError):
    """Abre o Chromium; falha de inicialização vira MissingDependency com motivo claro (BUG-021)."""
    try:
        return pw.chromium.launch(
            headless=headless,
            # Opcional: usar um Chromium/Chrome já instalado em vez do baixado pelo Playwright
            executable_path=os.getenv("ONU_BOT_CHROMIUM") or None,
            # ONUs usam certificado autoassinado e TLS antigo
            args=["--ignore-certificate-errors"],
        )
    except PlaywrightError as exc:
        if "Executable doesn't exist" in str(exc):
            raise MissingDependency(
                "Chromium do Playwright não instalado: python -m playwright install chromium"
            ) from None
        primeira = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
        raise MissingDependency(f"Chromium não iniciou: {primeira[:200]}") from None


# Envolve AlertEx/alert da página para guardar as mensagens de validação (BUG-014).
_CAPTURA_ALERTAS = """() => {
    window.__onuBotAvisos = window.__onuBotAvisos || [];
    for (const nome of ['AlertEx', 'alert']) {
        const original = window[nome];
        if (typeof original === 'function' && !original.__onuBot) {
            const embrulho = function (msg) {
                window.__onuBotAvisos.push(String(msg));
                return original.apply(this, arguments);
            };
            embrulho.__onuBot = true;
            window[nome] = embrulho;
        }
    }
}"""


def _safe_content(page, PlaywrightError, tentativas: int = 15) -> str:
    """page.content() tolerando navegação em andamento (BUG-013)."""
    import time

    for _ in range(tentativas):
        try:
            return page.content()
        except PlaywrightError:
            time.sleep(0.3)
    return ""


def _safe_eval(page, expr: str, default, PlaywrightError):
    try:
        return page.evaluate(expr)
    except PlaywrightError:
        return default


def _falha(page, mensagem: str, PlaywrightError) -> "BrowserApplyResult":
    """Resultado de falha com HTML e print da tela, para diagnóstico."""
    shot = b""
    try:
        shot = page.screenshot(full_page=True)
    except PlaywrightError:
        pass
    return BrowserApplyResult(False, mensagem, _safe_content(page, PlaywrightError), shot)


def _erro_de_rede(exc: Exception) -> str:
    """Resume o erro de rede do Chromium (ex.: 'conexão recusada (net::ERR_CONNECTION_REFUSED)')."""
    import re

    texto = str(exc)
    m = re.search(r"net::(ERR_[A-Z_]+)", texto)
    if not m:
        return texto.splitlines()[0][:200] if texto else type(exc).__name__
    nomes = {
        "ERR_CONNECTION_REFUSED": "conexão recusada",
        "ERR_CONNECTION_RESET": "conexão reiniciada pela ONU",
        "ERR_CONNECTION_CLOSED": "conexão fechada pela ONU",
        "ERR_CONNECTION_TIMED_OUT": "tempo de conexão esgotado",
        "ERR_TIMED_OUT": "tempo esgotado",
        "ERR_ADDRESS_UNREACHABLE": "endereço inalcançável",
        "ERR_NETWORK_CHANGED": "rede mudou durante o acesso",
        "ERR_EMPTY_RESPONSE": "ONU não respondeu (resposta vazia)",
        "ERR_SSL_PROTOCOL_ERROR": "erro de TLS",
    }
    codigo = m.group(1)
    return f"{nomes.get(codigo, 'erro de rede')} (net::{codigo})"
