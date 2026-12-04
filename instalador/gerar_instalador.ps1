<#
  Gera o ZIP do instalador a partir do código atual (rodar na pasta do projeto):
      powershell -ExecutionPolicy Bypass -File instalador\gerar_instalador.ps1
  Saída: dist\onu-dns-bot-<versão>-instalador.zip
  Antes: suba a versão em pyproject.toml e onu_dns_bot\__init__.py e rode os testes.
#>
$ErrorActionPreference = "Stop"
$Raiz = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Raiz

$Versao = (& python -c "import onu_dns_bot; print(onu_dns_bot.__version__)").Trim()
if ($LASTEXITCODE -ne 0) { throw "não foi possível ler a versão do pacote" }

& python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "testes falharam: instalador NÃO gerado" }

$Nome = "onu-dns-bot-$Versao-instalador"
$Tmp = Join-Path $Raiz "dist\$Nome"
if (Test-Path $Tmp) { Remove-Item $Tmp -Recurse -Force }
New-Item -ItemType Directory -Force -Path (Join-Path $Tmp "pacote") | Out-Null

& python -m pip wheel --no-deps -w (Join-Path $Tmp "pacote") . -q
if ($LASTEXITCODE -ne 0) { throw "falha ao gerar o .whl" }
foreach ($d in @("build", "onu_dns_bot.egg-info", "onu_dns_bot\onu_dns_bot.egg-info")) {
    if (Test-Path $d) { Remove-Item $d -Recurse -Force }
}

foreach ($arq in @("instalador\instalar.bat", "instalador\instalar.ps1", "instalador\desinstalar.bat",
                   "instalador\desinstalar.ps1", "instalador\LEIA-ME_INSTALACAO.txt",
                   "MANUAL_DE_OPERACAO.txt", "README.md", ".env.example", "hosts.example.txt")) {
    Copy-Item $arq $Tmp -Force
}

$Zip = Join-Path $Raiz "dist\$Nome.zip"
if (Test-Path $Zip) { Remove-Item $Zip -Force }
Compress-Archive -Path (Join-Path $Tmp "*") -DestinationPath $Zip
Remove-Item $Tmp -Recurse -Force
Write-Host "Instalador gerado: $Zip" -ForegroundColor Green
