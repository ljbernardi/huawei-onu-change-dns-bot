"""Linha de comando.

    python -m onu_dns_bot executar --hosts hosts.txt            # dry-run (padrão)
    python -m onu_dns_bot executar --hosts hosts.txt --aplicar  # altera de fato
    python -m onu_dns_bot capturar --host 10.0.0.1              # salva páginas p/ fixtures
"""

from __future__ import annotations

import argparse
import csv
import logging
import os
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from . import __version__
from .client import HuaweiONUClient
from .exceptions import LoginFailed, LoginIPRejected, LoginLocked, MissingDependency
from .config import load_credentials, read_targets
from .profiles import DEFAULT_PROFILE, PROFILES, get_profile
from .service import Result, process_host

CSV_FIELDS = [
    "host", "cliente", "modelo", "status", "esquema", "credencial", "dns_wan",
    "dns_antes", "dns_depois", "relay_antes", "relay_depois", "mensagem", "data_hora",
]


def setup_logging(log_dir: Path, verbose: bool) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(log_dir / "onu_dns_bot.log", encoding="utf-8"),
            logging.StreamHandler(sys.stderr),
        ],
    )
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("asyncio").setLevel(logging.WARNING)  # ruído do Playwright no -v
    from . import client as client_mod
    client_mod.DIAG_DIR = log_dir / "falhas"  # HTML + print das gravações que falharem


# BUG-022: célula que começa com estes caracteres vira fórmula no Excel/LibreOffice.
_PREFIXOS_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def _csv_seguro(valor) -> str:
    """Neutraliza injeção de fórmula: prefixa com apóstrofo o texto que começaria uma fórmula."""
    texto = "" if valor is None else str(valor)
    return "'" + texto if texto.startswith(_PREFIXOS_FORMULA) else texto


def _sim_nao(valor: bool | None) -> str:
    return "" if valor is None else ("sim" if valor else "nao")


def write_report(results: list[Result], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_FIELDS, delimiter=";")
        w.writeheader()
        for r in results:
            linha = {
                "host": r.host, "cliente": r.cliente, "modelo": r.modelo,
                "status": r.status, "esquema": r.esquema,
                "credencial": r.credencial or "", "dns_wan": ",".join(r.dns_wan),
                "dns_antes": ",".join(r.dns_antes), "dns_depois": ",".join(r.dns_depois),
                "relay_antes": _sim_nao(r.relay_antes), "relay_depois": _sim_nao(r.relay_depois),
                "mensagem": r.mensagem, "data_hora": r.data_hora,
            }
            w.writerow({k: _csv_seguro(v) for k, v in linha.items()})


def _schemes(args: argparse.Namespace) -> tuple[str, ...] | None:
    return tuple(x.strip() for x in args.esquemas.split(",")) if args.esquemas else None


def cmd_executar(args: argparse.Namespace) -> int:
    profile = get_profile(args.perfil)
    if args.aplicar and not profile.lan_dns_write_validated:
        # T-116: para antes de abrir qualquer ONU (senão cada uma gastaria um login à toa)
        print(f"Perfil '{profile.name}' não tem a gravação validada em ONU real: --aplicar recusado.\n"
              f"Rode sem --aplicar (dry-run) ou use um perfil validado: {', '.join(_perfis_validados())}.\n"
              "Para liberar um firmware novo, veja a seção 13 do MANUAL_DE_OPERACAO.txt.")
        return 2
    creds = load_credentials(args.env)
    lista = read_targets(args.hosts, ip_column=args.coluna_ip, client_column=args.coluna_cliente)
    targets = lista.targets[: args.limite] if args.limite else lista.targets
    for linha, valor in lista.ignorados:
        logging.warning("Linha %d ignorada (sem IP válido): %r", linha, valor)
    modo = "APLICAR" if args.aplicar else "DRY-RUN"
    logging.info(
        "Iniciando: %d ONUs (%d ignoradas, %d duplicadas), %d credenciais, modo %s",
        len(targets), len(lista.ignorados), lista.duplicados, len(creds), modo,
    )

    results: list[Result] = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [
            pool.submit(
                process_host, t.host, creds, profile, apply=args.aplicar, timeout=args.timeout,
                schemes=_schemes(args), port=args.porta, cliente=t.cliente,
                login_method=args.login, show_browser=args.mostrar_navegador,
            )
            for t in targets
        ]
        for i, fut in enumerate(as_completed(futures), start=1):
            results.append(fut.result())
            if i % 100 == 0:
                logging.info("Progresso: %d/%d", i, len(targets))

    ordem = {t.host: i for i, t in enumerate(targets)}
    results.sort(key=lambda r: ordem.get(r.host, 0))
    out = Path(args.saida) / f"relatorio_{datetime.now():%Y%m%d_%H%M%S}.csv"
    write_report(results, out)

    resumo = Counter(r.status for r in results)
    print(f"\nModo: {modo} | Relatório: {out}")
    for status, qtd in sorted(resumo.items()):
        print(f"  {status:<15} {qtd}")
    if lista.ignorados:
        print(f"  (linhas sem IP válido ignoradas: {len(lista.ignorados)} — ver log)")
    formato_novo = [r.host for r in results if r.status == "FALHA_PARSE" and "não reconhecido" in r.mensagem]
    if formato_novo:  # T-117: formato de DNS que a versão antiga trataria como automático
        print(f"  ATENÇÃO: {len(formato_novo)} ONU(s) com DNS da LAN em formato não reconhecido "
              f"(ex.: {', '.join(formato_novo[:3])}). Rode \"capturar\" numa delas e envie as páginas.")
    return 0 if all(r.sucesso for r in results) else 1


def _sanitize(html: str) -> str:
    html = re.sub(r"""(id=["']hwonttoken["'][^>]*value=["'])[^"']+""", r"\1TOKEN", html, flags=re.I)
    html = re.sub(r"""(var\s+Ssid\d\s*=\s*['"])[^'"]*""", r"\1SSID", html)
    return html


def cmd_capturar(args: argparse.Namespace) -> int:
    creds = load_credentials(args.env)
    if args.credencial:
        if not 1 <= args.credencial <= len(creds):
            print(f"--credencial deve estar entre 1 e {len(creds)}")
            return 2
        creds = [creds[args.credencial - 1]]
    profile = get_profile(args.perfil)
    client = HuaweiONUClient(args.host, profile, timeout=args.timeout, schemes=_schemes(args), port=args.porta,
                             login_method=args.login, show_browser=args.mostrar_navegador)
    client.detect_scheme()
    dest = Path(args.destino) / args.host.replace(":", "_")
    dest.mkdir(parents=True, exist_ok=True)
    try:
        client.login_any(creds)
    except (LoginFailed, LoginIPRejected, LoginLocked, MissingDependency) as exc:
        print(f"\nLogin falhou em {args.host} ({client.model or 'modelo ?'}): {exc}")
        if client.last_login_html:
            falha = dest / "login_falha.html"
            falha.write_text(_sanitize(client.last_login_html), encoding="utf-8")
            print(f"  página de login após a falha salva em {falha}")
        if client.last_login_cgi is not None:
            r = client.last_login_cgi
            (dest / "login_cgi_resposta.html").write_text(_sanitize(r.text), encoding="utf-8")
            linhas = [f"HTTP {r.status_code} {r.url}"]
            for k, v in r.headers.items():
                if k.lower() == "set-cookie":  # só o nome de cada cookie, nunca o valor
                    v = "; ".join(sorted({c.split("=", 1)[0].strip() for c in v.split(",") if "=" in c}))
                linhas.append(f"{k}: {v}")
            linhas.append("")
            linhas.append("Request headers enviados pelo robô:")
            for k, v in r.request.headers.items():
                if k.lower() == "cookie":
                    v = "; ".join(c.split("=", 1)[0].strip() for c in v.split(";")) + "  (só nomes)"
                linhas.append(f"{k}: {v}")
            (dest / "login_cgi_headers.txt").write_text("\n".join(linhas), encoding="utf-8")
            print(f"  resposta do login.cgi salva em {dest / 'login_cgi_resposta.html'} e login_cgi_headers.txt")
        return 2
    try:
        pages = {
            "home.html": profile.home_path,
            "menu_frame.html": "/frame.asp",  # lista as URLs reais de cada menu
            "wan.html": profile.wan_status_path,
            "waninfo.html": "/html/bbsp/waninfo/waninfo.asp",
            "lan_dns.html": profile.lan_dns_page_path,
        }
        for name, path in pages.items():
            try:
                (dest / name).write_text(_sanitize(client.fetch_raw(path)), encoding="utf-8")
                print(f"  salvo {dest / name}")
            except Exception as exc:  # noqa: BLE001 — captura o que der
                print(f"  falhou {path}: {exc}")
    finally:
        client.logout()
    print("\nRevise os arquivos antes de versionar: podem conter usuário/senha PPPoE e MACs.")
    return 0


def _perfis_validados() -> list[str]:
    return sorted(n for n, p in PROFILES.items() if p.lan_dns_write_validated)


def _inteiro(minimo: int, maximo: int | None = None):
    """Tipo argparse: inteiro dentro da faixa, com erro claro na própria CLI (T-114)."""
    def conv(texto: str) -> int:
        try:
            valor = int(texto)
        except ValueError:
            raise argparse.ArgumentTypeError(f"'{texto}' não é um número inteiro") from None
        if valor < minimo or (maximo is not None and valor > maximo):
            faixa = f"entre {minimo} e {maximo}" if maximo is not None else f"maior ou igual a {minimo}"
            raise argparse.ArgumentTypeError(f"{valor} fora da faixa: use um valor {faixa}")
        return valor
    return conv


def _timeout(texto: str) -> float:
    try:
        valor = float(texto)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{texto}' não é um número") from None
    if not 1 <= valor <= 300:
        raise argparse.ArgumentTypeError(f"{texto} fora da faixa: use entre 1 e 300 segundos")
    return valor


_ESQUEMAS_VALIDOS = ("http", "https")


def _esquemas(texto: str) -> str:
    itens = [x.strip().lower() for x in texto.split(",") if x.strip()]
    invalidos = [x for x in itens if x not in _ESQUEMAS_VALIDOS]
    if not itens or invalidos:
        raise argparse.ArgumentTypeError(
            f"esquema inválido: {', '.join(invalidos) or '(vazio)'}; use http, https ou http,https")
    return ",".join(dict.fromkeys(itens))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="onu_dns_bot", description="Ajusta DNS de ONUs Huawei")
    p.add_argument("--version", action="version", version=f"onu-dns-bot {__version__}")
    p.add_argument("--env", default=os.getenv("ONU_BOT_ENV", ".env"),
                   help="arquivo com as credenciais (padrão: .env, ou ONU_BOT_ENV do instalador)")
    p.add_argument("--perfil", default=DEFAULT_PROFILE, choices=sorted(PROFILES),
                   help="gravação (--aplicar) liberada só em: " + ", ".join(_perfis_validados()))
    p.add_argument("--timeout", type=_timeout, default=10, help="segundos por requisição (1–300)")
    p.add_argument("--porta", type=_inteiro(1, 65535), default=None, help="padrão do perfil (Vero: 80)")
    p.add_argument("--esquemas", type=_esquemas, default=None, help="ex.: https ou http,https (padrão do perfil)")
    p.add_argument("--logs", default="logs")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--login", choices=("http", "chromium"), default=None,
                   help="como fazer login (padrão do perfil; Vero: chromium)")
    p.add_argument("--mostrar-navegador", action="store_true",
                   help="abre o Chromium visível no login (para acompanhar/diagnosticar)")
    sub = p.add_subparsers(dest="comando", required=True)

    e = sub.add_parser("executar", help="verifica/ajusta DNS de uma lista de ONUs")
    e.add_argument("--hosts", required=True, help=".xlsx (coluna IP) ou .txt (um IP por linha)")
    e.add_argument("--coluna-ip", default="IP")
    e.add_argument("--coluna-cliente", default="Login")
    e.add_argument("--limite", type=_inteiro(0), default=0, help="processa só as N primeiras (piloto)")
    e.add_argument("--aplicar", action="store_true", help="grava as alterações (padrão: dry-run)")
    e.add_argument("--workers", type=_inteiro(1, 50), default=10, help="ONUs em paralelo (1–50)")
    e.add_argument("--saida", default="relatorios")
    e.set_defaults(func=cmd_executar)

    c = sub.add_parser("capturar", help="salva páginas reais de uma ONU para criar fixtures")
    c.add_argument("--host", required=True)
    c.add_argument("--destino", default="tests/fixtures/capturas")
    c.add_argument("--credencial", type=_inteiro(0), default=0,
                   help="testa só a credencial N do .env (1..3); evita gastar tentativas")
    c.set_defaults(func=cmd_capturar)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    setup_logging(Path(args.logs), args.verbose)
    return args.func(args)
