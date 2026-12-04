"""Cliente HTTP/HTTPS para a interface web das ONUs Huawei."""

from __future__ import annotations

import base64
import logging
import ssl
import time
import warnings
from datetime import datetime
from pathlib import Path
from typing import Callable, Sequence

import requests
import urllib3
from requests.adapters import HTTPAdapter

from . import parsers
from .config import Credential
from .exceptions import (
    ApplyFailed,
    ConnectionFailed,
    LoginFailed,
    LoginIPRejected,
    LoginLocked,
    MissingDependency,
    NotHuawei,
)
from .profiles import Profile

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
log = logging.getLogger(__name__)

USER_AGENT = "Mozilla/5.0 (onu-dns-bot)"

# Pasta para HTML/print de falhas na gravação (definida pela CLI: <logs>/falhas). None = não salva.
DIAG_DIR: Path | None = None


def legacy_ssl_context() -> ssl.SSLContext:
    """Contexto TLS tolerante: certificado autoassinado, cifras e renegociação antigas."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        ctx.set_ciphers("DEFAULT:@SECLEVEL=0")
    except ssl.SSLError:
        pass
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            ctx.minimum_version = ssl.TLSVersion.TLSv1
    except (ValueError, ssl.SSLError):
        pass
    ctx.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
    return ctx


class LegacyTLSAdapter(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        kwargs["ssl_context"] = legacy_ssl_context()
        return super().init_poolmanager(*args, **kwargs)


def split_host_port(target: str, default_port: int | None) -> tuple[str, int | None]:
    """'10.0.0.1:8080' -> ('10.0.0.1', 8080); '10.0.0.1' -> ('10.0.0.1', default_port)."""
    if target.count(":") == 1:
        host, port = target.split(":")
        if port.isdigit():
            return host, int(port)
    return target, default_port


class HuaweiONUClient:
    def __init__(
        self,
        host: str,
        profile: Profile,
        timeout: float = 10,
        schemes: Sequence[str] | None = None,
        session: requests.Session | None = None,
        port: int | None = None,
        login_method: str | None = None,
        show_browser: bool = False,
    ):
        self.host, self.port = split_host_port(host, port if port is not None else profile.default_port)
        self.profile = profile
        self.timeout = timeout
        self.schemes = tuple(schemes or profile.default_schemes)
        self.session = session or requests.Session()
        self.session.verify = False  # ONUs usam certificado autoassinado
        self.session.headers["User-Agent"] = USER_AGENT
        if profile.legacy_tls:
            self.session.mount("https://", LegacyTLSAdapter())
        self.scheme: str | None = None
        self.model: str = ""
        self._token: str | None = None
        self.last_login_html: str = ""  # resposta da última falha de login (diagnóstico)
        self.last_login_cgi: requests.Response | None = None  # resposta crua do login.cgi
        self.lan_relay: bool | None = None  # 'Enable DHCP Relay' lido na última get_lan_dns()
        self.login_method = login_method or profile.login_method
        self.show_browser = show_browser

    # ------------------------------------------------------------------ util
    def _base(self, scheme: str) -> str:
        return f"{scheme}://{self.host}" + (f":{self.port}" if self.port else "")

    @property
    def base_url(self) -> str:
        if not self.scheme:
            raise ConnectionFailed("esquema ainda não detectado")
        return self._base(self.scheme)

    def _url(self, path: str) -> str:
        return self.base_url + path

    def _get(self, path: str) -> requests.Response:
        return self.session.get(self._url(path), timeout=self.timeout)

    def _post(self, path: str, data: dict | None = None, **kw) -> requests.Response:
        return self.session.post(self._url(path), data=data, timeout=self.timeout, **kw)

    # ------------------------------------------------------------- conexão
    def detect_scheme(self) -> str:
        """Conecta, confirma que é Huawei e identifica o modelo (sem gastar login)."""
        errors = []
        for scheme in self.schemes:
            try:
                resp = self.session.get(self._base(scheme) + "/", timeout=self.timeout)
            except requests.RequestException as exc:
                errors.append(f"{scheme}: {type(exc).__name__}")
                continue
            self.scheme = scheme
            if not parsers.is_huawei(resp.text, self.profile):
                raise NotHuawei("tela inicial não é de ONU Huawei")
            self.model = parsers.parse_product_name(resp.text, self.profile)
            return scheme
        raise ConnectionFailed("sem resposta (" + "; ".join(errors) + ")")

    # --------------------------------------------------------------- login
    def _cookie_domain(self) -> str:
        # cookiejar guarda hosts sem ponto (ex.: 'onu1') como 'onu1.local'
        return self.host if "." in self.host else f"{self.host}.local"

    def _has_session_cookie(self) -> bool:
        return any(c.name == "Cookie" and "sid=" in (c.value or "") for c in self.session.cookies)

    def _encode_password(self, password: str) -> str:
        if self.profile.password_encoding == "base64":
            return base64.b64encode(password.encode()).decode()
        return password

    def login(self, cred: Credential) -> None:
        if self.login_method == "chromium":
            self._login_chromium(cred)
        else:
            self._login_http(cred)

    def _login_chromium(self, cred: Credential) -> None:
        """Login pelo Chromium; depois segue por HTTP com os cookies da sessão."""
        from .browser_login import chromium_login

        p = self.profile
        res = chromium_login(
            self.base_url, cred.user, cred.password,
            logged_in_markers=p.logged_in_markers or ("Logout",),
            timeout=max(self.timeout, 30), headless=not self.show_browser,
        )
        if not res.ok:
            self._raise_login_failure(cred, res.html, "Chromium")

        self.session.cookies.clear()
        for c in res.cookies:
            self.session.cookies.set(c["name"], c["value"], domain=self._cookie_domain(),
                                     path=c.get("path") or "/")
        if res.user_agent:  # mesma identidade do navegador que abriu a sessão
            self.session.headers["User-Agent"] = res.user_agent

        home = self._get(p.home_path)
        markers = p.logged_in_markers or ("Logout",)
        if not any(m in home.text for m in markers):
            raise LoginFailed(
                f"credencial '{cred.user}': login no Chromium OK, mas a ONU não aceitou "
                "a sessão fora do navegador (cookies transferidos não bastaram)"
            )
        self._token = parsers.extract_page_token(home.text)
        log.info("%s: login OK com usuário '%s' (Chromium)", self.host, cred.user)

    def _login_http(self, cred: Credential) -> None:
        p = self.profile
        self.session.cookies.clear()
        # Igual ao navegador: carrega a tela de login ANTES do token, mantendo
        # qualquer cookie que a ONU defina nela (BUG-010).
        self.session.get(self.base_url + "/", timeout=self.timeout)
        log.debug("%s: cookies após carregar a tela de login: %s",
                  self.host, sorted(c.name for c in self.session.cookies) or "nenhum")
        # Mesmo domínio/path que a ONU usa no Set-Cookie, para o sid SUBSTITUIR
        # este cookie em vez de duplicá-lo (BUG-005).
        self.session.cookies.set(
            "Cookie", f"body:Language:{p.language}:id=-1", domain=self._cookie_domain(), path="/"
        )
        # Mesmos headers que o navegador envia (Referer/Origin/XHR).
        browser_headers = {"Referer": self.base_url + "/", "Origin": self.base_url}
        token = parsers.clean_token(
            self._post(p.token_path, headers={**browser_headers, "X-Requested-With": "XMLHttpRequest"}).text
        )
        resp = self._post(
            p.login_path,
            data={
                "UserName": cred.user,
                "PassWord": self._encode_password(cred.password),
                "Language": p.language,
                "x.X_HW_Token": token,
            },
            headers=browser_headers,
        )
        self.last_login_cgi = resp
        log.debug(
            "%s: login.cgi HTTP %s, %d bytes, cookies=%s",
            self.host, resp.status_code, len(resp.content),
            sorted({f"{c.name}({'sid' if 'sid=' in (c.value or '') else 'sem sid'})" for c in self.session.cookies}),
        )
        locked = parsers.parse_lock_seconds(resp.text, p)
        if locked > 0:
            raise LoginLocked(locked)

        home = self._get(p.home_path)
        if p.logged_in_markers:
            logged = any(m in home.text for m in p.logged_in_markers)
        else:
            logged = self._has_session_cookie() and not parsers.is_login_page(home.text, p)
        log.debug("%s: %s HTTP %s, %d bytes, logado=%s",
                  self.host, p.home_path, home.status_code, len(home.content), logged)
        if not logged:
            # Sem FailStat/LoginTimes no login.cgi, a falha relê a página de login (/).
            self._raise_login_failure(cred, resp.text)
        self._token = parsers.extract_page_token(home.text) or token
        log.info("%s: login OK com usuário '%s'", self.host, cred.user)

    def _raise_login_failure(self, cred: Credential, html: str, extra: str = "") -> None:
        """Lê a página de login para dizer POR QUE a ONU recusou (BUG-007).

        A resposta do login.cgi costuma ser só um redirecionamento; nesse caso
        a página de login (/) traz FailStat/LoginTimes/LockLeftTime atualizados.
        """
        status = parsers.parse_login_status(html)
        if status is None:
            try:
                html = self.session.get(self.base_url + "/", timeout=self.timeout).text
                status = parsers.parse_login_status(html)
            except requests.RequestException:
                status = None
        self.last_login_html = html

        if status is not None:
            if status.fail_stat == "2":
                raise LoginIPRejected(
                    "a ONU recusa login a partir deste IP de origem (FailStat=2: "
                    "'Your IP address cannot be used for a login')"
                )
            if status.locked_seconds > 0:
                raise LoginLocked(status.locked_seconds)

        motivo = f"credencial '{cred.user}' recusada"
        if status is not None and status.login_times > 0:
            motivo += (
                f": usuário/senha incorretos (erro {status.login_times} de "
                f"{status.lock_num} antes do bloqueio)"
            )
        elif extra:
            motivo += f" ({extra})"
        raise LoginFailed(motivo)

    def login_any(
        self,
        credentials: Sequence[Credential],
        lock_max_wait: int = 65,
        sleep: Callable[[float], None] | None = None,
        pause: float = 2.0,
    ) -> int:
        """Tenta as credenciais em ordem. Retorna o índice (0-based) da que funcionou.

        `pause`: espera entre credenciais, para não disparar a proteção da ONU.
        LoginIPRejected interrompe na hora: trocar a senha não resolve.
        """
        sleep = sleep or time.sleep
        for idx, cred in enumerate(credentials):
            if idx and pause:
                sleep(pause)
            for attempt in (1, 2):
                try:
                    self.login(cred)
                    return idx
                except LoginFailed as exc:
                    log.info("%s: credencial #%d — %s", self.host, idx + 1, exc)
                    break
                except LoginLocked as exc:
                    if attempt == 1 and exc.seconds <= lock_max_wait:
                        log.warning("%s: bloqueado, aguardando %ss", self.host, exc.seconds)
                        sleep(exc.seconds + 2)
                        continue
                    raise
        raise LoginFailed(f"nenhuma das {len(credentials)} credenciais foi aceita")

    def logout(self) -> None:
        try:
            token = self._token or parsers.clean_token(self._post(self.profile.token_path).text)
            self._post(self.profile.logout_path, data={"x.X_HW_Token": token})
        except requests.RequestException:
            log.debug("%s: falha no logout (ignorada)", self.host)

    # ----------------------------------------------------------------- DNS
    def get_wan_dns(self) -> list[str]:
        return parsers.parse_wan_dns(self._get(self.profile.wan_status_path).text, self.profile)

    def get_lan_dns(self) -> tuple[list[str], str | None]:
        """DNS da LAN e token da página. Também atualiza `self.lan_relay` (DHCP Relay)."""
        html = self._get(self.profile.lan_dns_page_path).text
        self.lan_relay = parsers.parse_lan_dhcp_relay(html, self.profile)
        return parsers.parse_lan_dns(html, self.profile), parsers.extract_page_token(html)

    def set_lan_dns(self, dns: list[str], page_token: str | None, enable_relay: bool = False) -> None:
        """Grava o DNS do DHCP da LAN. Lista vazia = limpa os campos (automático).

        enable_relay=True marca 'Enable DHCP Relay' no mesmo Aplicar (T-021).
        """
        p = self.profile
        if not p.lan_dns_write_validated:
            raise ApplyFailed(
                f"gravação de DNS ainda não validada para o perfil '{p.name}' (T-103); "
                "nada foi alterado"
            )
        if p.lan_dns_write_method == "chromium":
            self._set_lan_dns_chromium(dns, enable_relay)
            return
        token = page_token or parsers.clean_token(self._post(p.token_path).text)
        path = (f"{p.lan_dns_set_path}?{p.lan_dns_param}={p.lan_dns_object}"
                f"&RequestFile={p.lan_dns_request_file}")
        data = {p.lan_dns_field: ",".join(dns), "x.X_HW_Token": token}
        if enable_relay and p.lan_relay_field:
            data[p.lan_relay_field] = "1"
        resp = self._post(path, data=data)
        if resp.status_code != 200:
            raise ApplyFailed(f"set.cgi retornou HTTP {resp.status_code}")

    def _set_lan_dns_chromium(self, dns: list[str], enable_relay: bool = False) -> None:
        """Abre a tela de DHCP no Chromium com a sessão atual, preenche e aplica."""
        from .browser_login import chromium_set_lan_dns

        cookies = [{"name": c.name, "value": c.value, "path": c.path or "/"} for c in self.session.cookies]
        res = chromium_set_lan_dns(
            self.base_url, self.profile.lan_dns_page_path, dns, cookies,
            user_agent=self.session.headers.get("User-Agent", ""),
            timeout=max(self.timeout, 30), headless=not self.show_browser,
            relay_field=self.profile.lan_relay_checkbox if enable_relay else "",
            apply_button=self.profile.lan_apply_button,
        )
        log.info("%s: gravação via Chromium: %s", self.host, res.message)
        if not res.ok:
            arquivos = self._salvar_diagnostico("aplicar", res.html, res.screenshot)
            raise ApplyFailed(res.message + (f" (tela salva em {arquivos})" if arquivos else ""))

    def _salvar_diagnostico(self, etapa: str, html: str, png: bytes) -> str:
        """Guarda HTML e print da tela de uma falha em DIAG_DIR (BUG-014). Retorna o prefixo."""
        if DIAG_DIR is None or not (html or png):
            return ""
        try:
            DIAG_DIR.mkdir(parents=True, exist_ok=True)
            nome = f"{self.host.replace(':', '_')}_{etapa}_{datetime.now():%Y%m%d_%H%M%S}"
            if html:
                (DIAG_DIR / f"{nome}.html").write_text(html, encoding="utf-8")
            if png:
                (DIAG_DIR / f"{nome}.png").write_bytes(png)
            return str(DIAG_DIR / nome) + ".*"
        except OSError as exc:
            log.warning("%s: não foi possível salvar o diagnóstico: %s", self.host, exc)
            return ""

    def fetch_raw(self, path: str) -> str:
        return self._get(path).text
