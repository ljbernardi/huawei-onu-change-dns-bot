<#
  Instalador do onu-dns-bot (Windows).

  Uso:  instalar.bat                      (instala em %USERPROFILE%\onu-dns-bot)
        instalar.bat -Destino D:\onu-dns-bot
        instalar.bat -SemAtalho           (não cria atalho na Área de Trabalho)

  Rodar de novo = ATUALIZAR: troca o programa e mantém .env, logs e relatórios.
  Requisitos: Windows 10/11, Python 3.10+ (o instalador oferece instalar via winget)
  e internet (bibliotecas Python e Chromium).
#>
param(
    [string]$Destino = (Join-Path $env:USERPROFILE "onu-dns-bot"),
    [switch]$SemAtalho
)

$ErrorActionPreference = "Stop"
$Origem = Split-Path -Parent $MyInvocation.MyCommand.Path

function Etapa([string]$texto) { Write-Host ""; Write-Host "==> $texto" -ForegroundColor Cyan }
function Falha([string]$texto) {
    Write-Host ""; Write-Host "ERRO: $texto" -ForegroundColor Red
    try { Stop-Transcript | Out-Null } catch {}
    exit 1
}
function Executar([string]$exe, [string[]]$argumentos, [string]$descricao) {
    & $exe @argumentos
    if ($LASTEXITCODE -ne 0) { Falha "$descricao falhou (código $LASTEXITCODE)." }
}

# ---------------------------------------------------------------- pacote
$Wheel = Get-ChildItem -Path (Join-Path $Origem "pacote") -Filter "onu_dns_bot-*.whl" -ErrorAction SilentlyContinue |
         Sort-Object Name | Select-Object -Last 1
if (-not $Wheel) { Falha "pacote .whl não encontrado em '$Origem\pacote'. Extraia o ZIP inteiro antes de instalar." }
$Versao = ($Wheel.Name -split "-")[1]

New-Item -ItemType Directory -Force -Path $Destino | Out-Null
Start-Transcript -Path (Join-Path $Destino "instalacao.log") -Append | Out-Null
Write-Host "onu-dns-bot $Versao  ->  $Destino" -ForegroundColor Green

# ---------------------------------------------------------------- Python
Etapa "1/6 Procurando Python 3.10 ou mais novo"
function Testar-Python([string]$exe, [string[]]$prefixo) {
    try {
        $saida = & $exe @prefixo -c "import sys; print('OK' if sys.version_info >= (3, 10) else 'VELHO', sys.version.split()[0])" 2>$null
        if ($LASTEXITCODE -eq 0 -and $saida -match "^OK") { return $true }
    } catch {}
    return $false
}
$Py = $null; $PyArgs = @()
if (Get-Command py -ErrorAction SilentlyContinue) {
    if (Testar-Python "py" @("-3")) { $Py = "py"; $PyArgs = @("-3") }
}
if (-not $Py -and (Get-Command python -ErrorAction SilentlyContinue)) {
    if (Testar-Python "python" @()) { $Py = "python" }
}
if (-not $Py) {
    Write-Host "Python 3.10+ não encontrado." -ForegroundColor Yellow
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        $resp = Read-Host "Instalar o Python 3.12 agora pelo winget? (S/N)"
        if ($resp -match "^[sS]") {
            Executar "winget" @("install", "-e", "--id", "Python.Python.3.12", "--scope", "user",
                                "--accept-package-agreements", "--accept-source-agreements") "Instalação do Python"
            $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" +
                        [Environment]::GetEnvironmentVariable("Path", "Machine")
            if (Testar-Python "py" @("-3")) { $Py = "py"; $PyArgs = @("-3") }
            elseif (Testar-Python "python" @()) { $Py = "python" }
        }
    }
    if (-not $Py) {
        Falha "instale o Python 3.10+ (python.org, marque 'Add python.exe to PATH') e rode o instalador de novo."
    }
}
$PyVersao = & $Py @PyArgs -c "import sys; print(sys.version.split()[0])"
Write-Host "Python $PyVersao ($Py $PyArgs)"

# ---------------------------------------------------------------- ambiente
Etapa "2/6 Criando ambiente Python isolado (.venv)"
$VenvPy = Join-Path $Destino ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPy)) {
    Executar $Py ($PyArgs + @("-m", "venv", (Join-Path $Destino ".venv"))) "Criação do .venv"
} else { Write-Host "Já existe: será reaproveitado (atualização)." }

Etapa "3/6 Instalando o onu-dns-bot $Versao e as bibliotecas"
Executar $VenvPy @("-m", "pip", "install", "--upgrade", "pip", "--disable-pip-version-check", "-q") "Atualização do pip"
Executar $VenvPy @("-m", "pip", "install", $Wheel.FullName, "--disable-pip-version-check", "-q") "Instalação das bibliotecas"
# Garante a versão deste pacote mesmo se já houver uma instalada com o mesmo número
Executar $VenvPy @("-m", "pip", "install", "--force-reinstall", "--no-deps", $Wheel.FullName,
                   "--disable-pip-version-check", "-q") "Instalação do onu-dns-bot"

Etapa "4/6 Instalando o Chromium (login e gravação nas ONUs)"
Executar $VenvPy @("-m", "playwright", "install", "chromium") "Instalação do Chromium"

# ---------------------------------------------------------------- arquivos
Etapa "5/6 Copiando documentação e criando atalhos"
$PastaPacote = Join-Path $Destino "pacote"
New-Item -ItemType Directory -Force -Path $PastaPacote | Out-Null
Copy-Item $Wheel.FullName $PastaPacote -Force
foreach ($arq in @("MANUAL_DE_OPERACAO.txt", "README.md", ".env.example", "hosts.example.txt",
                   "LEIA-ME_INSTALACAO.txt", "desinstalar.bat", "desinstalar.ps1")) {
    $src = Join-Path $Origem $arq
    if (Test-Path $src) { Copy-Item $src $Destino -Force }
}
foreach ($pasta in @("logs", "relatorios")) { New-Item -ItemType Directory -Force -Path (Join-Path $Destino $pasta) | Out-Null }

$EnvArq = Join-Path $Destino ".env"
$EnvNovo = $false
if (-not (Test-Path $EnvArq)) {
    Copy-Item (Join-Path $Destino ".env.example") $EnvArq
    $EnvNovo = $true
    Write-Host ".env criado a partir do modelo: PREENCHA as credenciais." -ForegroundColor Yellow
} else { Write-Host ".env existente mantido." }

# Lançador: usa o .env da pasta de instalação de qualquer diretório
$Lancador = @"
@echo off
rem Lancador do onu-dns-bot (gerado pelo instalador)
if not defined ONU_BOT_ENV set "ONU_BOT_ENV=%~dp0.env"
"%~dp0.venv\Scripts\python.exe" -m onu_dns_bot %*
"@
Set-Content -Path (Join-Path $Destino "onu-dns-bot.bat") -Value $Lancador -Encoding ASCII

# Terminal já na pasta do robô, com o comando onu-dns-bot disponível
$Terminal = @"
@echo off
cd /d "%~dp0"
set "PATH=%~dp0;%PATH%"
title onu-dns-bot
echo.
echo  onu-dns-bot - terminal pronto nesta pasta.
echo  Exemplos:
echo    onu-dns-bot --version
echo    onu-dns-bot executar --hosts hosts.txt
echo    onu-dns-bot -v executar --hosts hosts.txt --aplicar --workers 1
echo  Manual: MANUAL_DE_OPERACAO.txt
echo.
cmd /k
"@
Set-Content -Path (Join-Path $Destino "Abrir_terminal_onu-dns-bot.bat") -Value $Terminal -Encoding ASCII

if (-not $SemAtalho) {
    try {
        $Shell = New-Object -ComObject WScript.Shell
        $Atalho = $Shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "onu-dns-bot.lnk"))
        $Atalho.TargetPath = Join-Path $Destino "Abrir_terminal_onu-dns-bot.bat"
        $Atalho.WorkingDirectory = $Destino
        $Atalho.Description = "Terminal do onu-dns-bot"
        $Atalho.Save()
        Write-Host "Atalho 'onu-dns-bot' criado na Área de Trabalho."
    } catch { Write-Host "Não foi possível criar o atalho (seguindo sem ele)." -ForegroundColor Yellow }
}

# ---------------------------------------------------------------- verificação
Etapa "6/6 Verificando a instalação"
Executar (Join-Path $Destino "onu-dns-bot.bat") @("--version") "Teste do comando"
Executar $VenvPy @("-c", "from playwright.sync_api import sync_playwright; import openpyxl, requests, dotenv; print('Bibliotecas OK')") "Teste das bibliotecas"

Write-Host ""
Write-Host "Instalação concluída: $Destino" -ForegroundColor Green
Write-Host "Próximos passos:"
if ($EnvNovo) { Write-Host "  1) Preencha as credenciais em: $EnvArq (senhas entre aspas simples)" }
Write-Host "  2) Abra o atalho 'onu-dns-bot' (ou Abrir_terminal_onu-dns-bot.bat)"
Write-Host "  3) Teste em uma ONU:  onu-dns-bot executar --hosts hosts.txt --workers 1"
try { Stop-Transcript | Out-Null } catch {}

if ($EnvNovo) {
    $resp = Read-Host "Abrir o .env no Bloco de Notas agora? (S/N)"
    if ($resp -match "^[sS]") { Start-Process notepad.exe $EnvArq }
}
