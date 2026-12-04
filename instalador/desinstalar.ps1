<#
  Desinstala o onu-dns-bot da pasta onde este script está.
  Padrão: remove programa, ambiente Python e atalhos, MANTENDO .env, logs,
  relatórios e planilhas. Use -RemoverTudo para apagar a pasta inteira.
  O Chromium do Playwright (%LOCALAPPDATA%\ms-playwright) não é removido,
  pois pode ser usado por outros programas.
#>
param([switch]$RemoverTudo)

$ErrorActionPreference = "Stop"
$Pasta = Split-Path -Parent $MyInvocation.MyCommand.Path
$Atalho = Join-Path ([Environment]::GetFolderPath("Desktop")) "onu-dns-bot.lnk"

if (-not (Test-Path (Join-Path $Pasta "onu-dns-bot.bat"))) {
    Write-Host "Esta pasta não parece ser uma instalação do onu-dns-bot: $Pasta" -ForegroundColor Red
    exit 1
}

if ($RemoverTudo) {
    Write-Host "ATENÇÃO: isto apaga a pasta inteira, incluindo .env, logs e relatórios:" -ForegroundColor Yellow
    Write-Host "  $Pasta"
    $resp = Read-Host "Digite APAGAR para confirmar"
    if ($resp -ne "APAGAR") { Write-Host "Cancelado."; exit 0 }
    if (Test-Path $Atalho) { Remove-Item $Atalho -Force }
    Set-Location $env:USERPROFILE
    Remove-Item $Pasta -Recurse -Force
    Write-Host "onu-dns-bot removido por completo."
    exit 0
}

$resp = Read-Host "Remover o onu-dns-bot de '$Pasta' (mantém .env, logs e relatórios)? (S/N)"
if ($resp -notmatch "^[sS]") { Write-Host "Cancelado."; exit 0 }
foreach ($item in @(".venv", "pacote", "onu-dns-bot.bat", "Abrir_terminal_onu-dns-bot.bat")) {
    $alvo = Join-Path $Pasta $item
    if (Test-Path $alvo) { Remove-Item $alvo -Recurse -Force }
}
if (Test-Path $Atalho) { Remove-Item $Atalho -Force }
Write-Host "Programa removido. Mantidos: .env, logs, relatórios e documentação em $Pasta"
