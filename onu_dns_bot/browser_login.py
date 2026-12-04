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
        try:
            browser = pw.chromium.launch(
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
            raise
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
            page.fill("#txt_Username", user)
            page.fill("#txt_Password", password)

            # O botão chama SubmitForm(): pede o token, grava o cookie e envia o form.
            try:
                with page.expect_navigation(wait_until="domcontentloaded"):
                    page.evaluate("SubmitForm()")
            except PlaywrightTimeout:
                # Sem resposta ao login (ONU lenta ou formulário não enviado): falha de login
                # com a página atual, para o cliente ler o motivo (LoginTimes/bloqueio).
                return BrowserLoginResult(False, page.content(), page.url)

            # login.cgi devolve "Waiting..." e redireciona (top.location) para / ou
            # /index.asp. Aguarda a página final: home logada ou tela de login com erro.
            html, ok = _wait_result(page, logged_in_markers, timeout, PlaywrightError, PlaywrightTimeout)

            result = BrowserLoginResult(
                ok=ok,
                html=html,
                url=page.url,
                user_agent=page.evaluate("navigator.userAgent"),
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
    apply_button: str = "#btnApply_ex",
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
        browser = pw.chromium.launch(
            headless=headless,
            executable_path=os.getenv("ONU_BOT_CHROMIUM") or None,
            args=["--ignore-certificate-errors"],
        )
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
            if page.locator("#txt_Password").count():
                return BrowserApplyResult(False, "sessão não aceita: a ONU mostrou a tela de login")
            try:
                page.wait_for_selector(pri_field, state="attached")
            except PlaywrightTimeout:
                return BrowserApplyResult(False, f"campo {pri_field} não encontrado na tela de DHCP",
                                          page.content())
            if page.locator(pri_field).is_disabled():
                return BrowserApplyResult(False, "campo de DNS desabilitado para este usuário na ONU",
                                          page.content())

            relay_msg = ""
            if relay_field:
                relay = page.locator(f"input{relay_field}")
                if not relay.count():
                    relay = page.locator(relay_field)
                if not relay.count():
                    return BrowserApplyResult(False, "checkbox 'Enable DHCP Relay' não encontrado; nada foi aplicado",
                                              page.content())
                relay = relay.first
                if relay.is_disabled():
                    return BrowserApplyResult(False, "checkbox 'Enable DHCP Relay' bloqueado para este usuário; "
                                              "nada foi aplicado", page.content())
                if not relay.is_checked():
                    relay.check()
                    relay_msg = "; DHCP Relay marcado"
                else:
                    relay_msg = "; DHCP Relay já estava marcado"

            # Lista vazia = apagar os dois campos (DNS automático, usa o da WAN).
            page.fill(pri_field, dns[0] if dns else "")
            page.fill(sec_field, dns[1] if len(dns) > 1 else "")
            try:
                with page.expect_navigation(wait_until="load", timeout=ms):
                    page.click(apply_button)
            except PlaywrightTimeout:
                motivo = "; ".join(dialogs) or "a página não enviou o formulário"
                return BrowserApplyResult(False, f"ONU não aceitou a gravação: {motivo}", page.content())
            except PlaywrightError as exc:
                return BrowserApplyResult(False, f"erro no Chromium ao aplicar: {exc}")

            html = page.content()
            log.debug("Chromium: Aplicar enviado, url=%s, alertas=%s", page.url, dialogs or "nenhum")
            # O formulário foi enviado; a releitura do DNS (feita por quem chamou) confirma.
            extra = f" (alertas: {'; '.join(dialogs)})" if dialogs else ""
            return BrowserApplyResult(True, "formulário de DHCP aplicado" + relay_msg + extra, html)
        finally:
            browser.close()
