"""Carga de credenciais (via .env / variáveis de ambiente — nunca no código)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

MAX_CREDENTIALS = 3


@dataclass(frozen=True)
class Credential:
    user: str
    password: str

    def __repr__(self) -> str:  # nunca expõe a senha em logs/tracebacks
        return f"Credential(user={self.user!r}, password='***')"


def load_credentials(env_file: str | Path | None = ".env") -> list[Credential]:
    if env_file and Path(env_file).exists():
        from dotenv import load_dotenv

        load_dotenv(env_file, override=False)

    creds: list[Credential] = []
    for i in range(1, MAX_CREDENTIALS + 1):
        user = os.getenv(f"ONU_CRED_{i}_USER")
        pwd = os.getenv(f"ONU_CRED_{i}_PASS")
        if user and pwd is not None:
            creds.append(Credential(user, pwd))
    if not creds:
        raise ValueError(
            "Nenhuma credencial configurada. Preencha ONU_CRED_1_USER/ONU_CRED_1_PASS "
            "(até 3 combinações) no arquivo .env"
        )
    return creds


_IPV4_RE = re.compile(
    r"(?<![\d.])(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?:\.(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3}(?::\d{1,5})?(?![\d.])"
)


@dataclass(frozen=True)
class Target:
    host: str          # IP (opcionalmente com :porta)
    cliente: str = ""  # login do cliente, quando vier da planilha


@dataclass
class HostsReport:
    targets: list[Target]
    ignorados: list[tuple[int, str]]  # (linha, valor original) sem IP válido
    duplicados: int = 0


def extract_ip(value) -> str | None:
    """'177.137.57.244(Radius)' -> '177.137.57.244'. Vazio/inválido -> None."""
    if value is None:
        return None
    m = _IPV4_RE.search(str(value))
    return m.group(0) if m else None


def _dedupe(rows: list[tuple[int, object, str]]) -> HostsReport:
    targets: list[Target] = []
    seen: set[str] = set()
    ignorados: list[tuple[int, str]] = []
    dup = 0
    for line_no, raw, cliente in rows:
        ip = extract_ip(raw)
        if not ip:
            ignorados.append((line_no, "" if raw is None else str(raw)))
        elif ip in seen:
            dup += 1
        else:
            seen.add(ip)
            targets.append(Target(ip, cliente))
    return HostsReport(targets, ignorados, dup)


def read_targets(path: str | Path, ip_column: str = "IP", client_column: str = "Login") -> HostsReport:
    """Lê alvos de .xlsx (colunas por nome no cabeçalho) ou .txt (um IP por linha)."""
    path = Path(path)
    if path.suffix.lower() in {".xlsx", ".xlsm"}:
        from openpyxl import load_workbook

        wb = load_workbook(path, read_only=True, data_only=True)
        rows_iter = wb.active.iter_rows(values_only=True)
        header = [str(h).strip().lower() if h is not None else "" for h in next(rows_iter)]
        try:
            ip_idx = header.index(ip_column.lower())
        except ValueError:
            raise ValueError(f"coluna '{ip_column}' não encontrada; colunas: {header}") from None
        cli_idx = header.index(client_column.lower()) if client_column.lower() in header else None
        rows = []
        for n, row in enumerate(rows_iter, start=2):
            if not row or all(c is None for c in row):
                continue
            cliente = str(row[cli_idx]).strip() if cli_idx is not None and row[cli_idx] else ""
            rows.append((n, row[ip_idx] if ip_idx < len(row) else None, cliente))
        wb.close()
        return _dedupe(rows)

    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        value = line.split("#", 1)[0].strip()
        if value:
            rows.append((n, value, ""))
    return _dedupe(rows)


def read_hosts(path: str | Path) -> list[str]:
    """Compatibilidade: apenas a lista de IPs."""
    return [t.host for t in read_targets(path).targets]
