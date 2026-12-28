"""Funções puras de parse das páginas da ONU (fáceis de testar com fixtures)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .exceptions import ParseError
from .profiles import Profile

IPV4 = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?:\.(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3}"
_IPV4_RE = re.compile(rf"^{IPV4}$")
_DNS_LIST_RE = re.compile(rf"^\s*{IPV4}(?:\s*,\s*{IPV4})+\s*$")
_WAN_CTOR_RE = re.compile(r"new\s+(\w*Wan\w*)\s*\(", re.IGNORECASE)
_JS_ESC_RE = re.compile(r"\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|.)", re.DOTALL)
_TOKEN_RES = (
    re.compile(r"""id=["']hwonttoken["'][^>]*value=["']([^"']+)["']""", re.I),
    re.compile(r"""value=["']([^"']+)["'][^>]*id=["']hwonttoken["']""", re.I),
    re.compile(r"""name=["']onttoken["'][^>]*value=["']([^"']+)["']""", re.I),
)
_INVALID_DNS = {"0.0.0.0", "255.255.255.255"}


def decode_js_string(s: str) -> str:
    """Decodifica escapes JS. Firmwares Huawei escrevem IPs como 8\\x2e8\\x2e8\\x2e8."""

    def rep(m: re.Match) -> str:
        e = m.group(1)
        if e[0] in "xu" and len(e) > 1:
            return chr(int(e[1:], 16))
        return {"n": "\n", "t": "\t", "r": "\r"}.get(e, e)

    return _JS_ESC_RE.sub(rep, s)


def clean_token(text: str) -> str:
    """Remove BOM/espaços do token retornado por GetRandCount.asp."""
    return text.replace("﻿", "").strip()


def split_dns(value: str | None) -> list[str]:
    """Converte '8.8.8.8, 1.1.1.1' em lista de IPv4 válidos (ignora vazios e 0.0.0.0)."""
    if not value:
        return []
    out: list[str] = []
    for part in re.split(r"[,;\s]+", decode_js_string(value)):
        part = part.strip()
        if part and _IPV4_RE.match(part) and part not in _INVALID_DNS and part not in out:
            out.append(part)
    return out


def split_dns_strict(value: str | None) -> list[str]:
    """Como split_dns, mas um trecho que não é IPv4 gera ParseError (BUG-018).

    Vazio e 0.0.0.0/255.255.255.255 continuam valendo como "sem DNS". Assim um formato
    novo ou texto inesperado no campo nunca é confundido com DNS automático.
    """
    if not value:
        return []
    out: list[str] = []
    for part in re.split(r"[,;\s]+", decode_js_string(value)):
        part = part.strip()
        if not part or part in _INVALID_DNS:
            continue
        if not _IPV4_RE.match(part):
            raise ParseError(f"valor de DNS da LAN não reconhecido: {value[:60]!r}")
        if part not in out:
            out.append(part)
    return out


def parse_js_args(text: str, start: int) -> list[str]:
    """Lê os argumentos de uma chamada JS a partir do índice logo após '('."""
    args: list[str] = []
    cur: list[str] = []
    quoted = False
    quote: str | None = None
    depth = 0
    i = start

    def finish() -> str:
        raw = "".join(cur)
        return decode_js_string(raw).strip() if quoted else raw.strip()

    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\" and i + 1 < len(text):
                cur.append(text[i : i + 2])
                i += 2
                continue
            if c == quote:
                quote = None
            else:
                cur.append(c)
        elif c in "\"'":
            quote, quoted = c, True
        elif c in "([{":
            depth += 1
            cur.append(c)
        elif c in ")]}":
            if depth == 0:
                args.append(finish())
                return args
            depth -= 1
            cur.append(c)
        elif c == "," and depth == 0:
            args.append(finish())
            cur, quoted = [], False
        else:
            cur.append(c)
        i += 1
    return args


_SCRIPT_RE = re.compile(r"<script\b[^>]*>.*?</script>", re.I | re.S)


def extract_page_token(html: str) -> str | None:
    """Token do <input id=hwonttoken> REAL da página.

    Ignora o conteúdo de <script>: no index.asp da HG8145V5 o token aparece
    dentro de document.write() de ramos que não executam (BUG-006).
    """
    visible = _SCRIPT_RE.sub("", html)
    for rx in _TOKEN_RES:
        m = rx.search(visible)
        if m:
            return m.group(1)
    return None


def is_huawei(html: str, profile: Profile) -> bool:
    return bool(re.search(profile.vendor_regex, html, flags=re.I))


def parse_product_name(html: str, profile: Profile) -> str:
    m = re.search(profile.product_regex, html)
    return decode_js_string(m.group(1)) if m else ""


def is_login_page(html: str, profile: Profile) -> bool:
    return any(marker in html for marker in profile.login_form_markers)


def parse_lock_seconds(html: str, profile: Profile) -> int:
    """Segundos de bloqueio REAL. LockLeftTime > 0 sozinho não basta (BUG-009):
    a página da HG8145V5 só bloqueia com LoginTimes >= errloginlockNum ou FailStat=1."""
    status = parse_login_status(html)
    if status is not None:
        return status.locked_seconds
    m = re.search(profile.lock_regex, html)
    return int(m.group(1)) if m else 0


@dataclass(frozen=True)
class LoginStatus:
    """Variáveis JS da página de login Huawei que explicam a última falha."""

    fail_stat: str = "0"    # '1' = tentativas demais; '2' = IP de origem não autorizado
    login_times: int = 0    # erros seguidos de usuário/senha
    lock_left: int = 0      # segundos restantes de bloqueio
    lock_time: int = 60     # duração do bloqueio
    lock_num: int = 3       # erros até bloquear (errloginlockNum)

    @property
    def locked_seconds(self) -> int:
        """Mesma regra do JS da página de login (setErrorStatus)."""
        if self.fail_stat == "1":
            return self.lock_left or self.lock_time
        if self.lock_left > 0 and self.login_times >= self.lock_num:
            return self.lock_left
        return 0


def _js_var(html: str, name: str) -> str | None:
    m = re.search(rf"""var\s+{name}\s*=\s*['"]?([^'";\s]*)""", html)
    return m.group(1) if m else None


def _to_int(value: str | None, default: int) -> int:
    return int(value) if value and value.isdigit() else default


def parse_login_status(html: str) -> LoginStatus | None:
    """Lê FailStat/LoginTimes/LockLeftTime. None se a página não for a de login."""
    fail_stat = _js_var(html, "FailStat")
    login_times = _js_var(html, "LoginTimes")
    if fail_stat is None and login_times is None:
        return None
    return LoginStatus(
        fail_stat=fail_stat or "0",
        login_times=_to_int(login_times, 0),
        lock_left=_to_int(_js_var(html, "LockLeftTime"), 0),
        lock_time=_to_int(_js_var(html, "LockTime"), 60),
        lock_num=_to_int(_js_var(html, "errloginlockNum"), 3),
    )


def parse_wan_dns(html: str, profile: Profile) -> list[str]:
    """DNS da WAN de internet conectada (ex.: 1_INTERNET_R_VID_10, status Connected)."""
    for m in _WAN_CTOR_RE.finditer(html):
        args = parse_js_args(html, m.end())
        if profile.wan_name_filter.lower() not in " ".join(args).lower():
            continue
        if not any(a.lower() == "connected" for a in args):
            continue
        if profile.wan_dns_arg_index is not None:
            idx = profile.wan_dns_arg_index
            candidate = args[idx] if idx < len(args) else ""
        else:
            candidate = next((a for a in args if _DNS_LIST_RE.match(a)), "")
        dns = split_dns(candidate)
        if dns:
            return dns
    raise ParseError("DNS da WAN de internet conectada não encontrado")


def parse_lan_dhcp_relay(html: str, profile: Profile) -> bool | None:
    """'Enable DHCP Relay' da LAN. None = perfil/página sem essa informação."""
    if not profile.lan_dns_ctor or profile.lan_relay_arg_index is None:
        return None
    m = re.search(rf"new\s+{re.escape(profile.lan_dns_ctor)}\s*\(", html)
    if not m:
        return None
    args = parse_js_args(html, m.end())
    if profile.lan_relay_arg_index >= len(args):
        return None
    return args[profile.lan_relay_arg_index].strip() == "1"


def parse_lan_dns(html: str, profile: Profile) -> list[str]:
    """DNS configurado no servidor DHCP da LAN. Lista vazia = automático."""
    if profile.lan_dns_ctor:
        m = re.search(rf"new\s+{re.escape(profile.lan_dns_ctor)}\s*\(", html)
        if m:
            args = parse_js_args(html, m.end())
            for idx in profile.lan_dns_arg_indexes:
                dns = split_dns_strict(args[idx]) if idx < len(args) else []
                if dns:
                    return dns
            if len(args) > max(profile.lan_dns_arg_indexes, default=0):
                return []  # campos existem e estão vazios: DNS automático
            raise ParseError(f"'{profile.lan_dns_ctor}' com {len(args)} argumentos (esperado mais)")
    for pattern in profile.lan_dns_patterns:
        matches = re.findall(pattern, html, flags=re.IGNORECASE)
        if matches:
            return split_dns_strict(",".join(matches))
    raise ParseError("campo de DNS da LAN não encontrado na página")
