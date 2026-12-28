#!/usr/bin/env python3
"""Notas de release de uma versão, para o fluxo .github/workflows/release.yml.

Uso:
  python scripts/release_notes.py              # notas da versão atual (pyproject.toml)
  python scripts/release_notes.py 0.4.5        # versão específica
  python scripts/release_notes.py --check      # confere a versão nos 2 arquivos e no CHANGELOG; imprime a versão

Notas: seção "## [X.Y.Z]" do CHANGELOG.md. Sai com erro se a versão não estiver lá, para uma
versão nunca ser publicada sem notas.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

# ONU_ROOT permite rodar este script sobre outro checkout (ex.: o código de uma tag antiga)
ROOT = Path(os.environ.get("ONU_ROOT") or Path(__file__).resolve().parent.parent).resolve()
REPO = "ljbernardi/huawei-onu-change-dns-bot"


def versions() -> dict[str, str]:
    found = {}
    m = re.search(r'^version\s*=\s*"([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    found["pyproject.toml"] = m[1] if m else ""
    m = re.search(r'__version__\s*=\s*"([^"]+)"', (ROOT / "onu_dns_bot/__init__.py").read_text(encoding="utf-8"))
    found["onu_dns_bot/__init__.py"] = m[1] if m else ""
    return found


def changelog_section(version: str) -> str | None:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    m = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.M | re.S)
    if not m:
        return None
    body = re.sub(r"\n-{3,}\s*$", "", m[1].strip()).strip()
    return body or None


def install_section(version: str) -> str:
    zip_ = f"onu-dns-bot-{version}-instalador.zip"
    return f"""### Instalar ou atualizar

**Windows (instalador):** baixe `{zip_}`, extraia e rode `instalar.bat`. Na atualização, o `.env`, os logs
e os relatórios são mantidos.

**Linux / pasta do projeto (git):**

```bash
git pull
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m pytest -q
```

Anexos: `{zip_}` (instalador Windows), `onu_dns_bot-{version}-py3-none-any.whl` (o pacote) e `SHA256SUMS`
(conferir com `sha256sum -c SHA256SUMS`)."""


def main(argv: list[str]) -> int:
    # BUG-023: no Windows a saída padrão é cp1252; as notas (com acentos) saem sempre em UTF-8
    for fluxo in (sys.stdout, sys.stderr):
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(encoding="utf-8")
    found = versions()
    current = found["pyproject.toml"]
    if "--check" in argv:
        problemas = []
        if len(set(found.values())) != 1 or not current:
            problemas.append("versão diferente entre os arquivos: "
                             + ", ".join(f"{k}={v or '?'}" for k, v in found.items()))
        if current and changelog_section(current) is None:
            problemas.append(f"CHANGELOG.md sem a seção '## [{current}]'")
        if problemas:
            for p in problemas:
                print(f"ERRO: {p}", file=sys.stderr)
            return 1
        print(current)
        return 0
    version = argv[0] if argv else current
    notes = changelog_section(version)
    if notes is None:
        print(f"ERRO: CHANGELOG.md sem a seção '## [{version}]'", file=sys.stderr)
        return 1
    print(f"{notes}\n\n{install_section(version)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
