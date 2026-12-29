$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$identificadorCompilacao = Get-Date -Format "yyyy.MM.dd.HHmmss"
Set-Content -LiteralPath "preencher_jira/_versao_compilacao.py" -Value "COMPILACAO = `"$identificadorCompilacao`"" -Encoding utf8
pipenv run pyinstaller --onefile --windowed --name PreencherJira --specpath build --hidden-import selenium.webdriver.chrome.webdriver interface.py
if ($LASTEXITCODE -ne 0) {
    throw "Falha ao gerar o executável."
}
Write-Host "Executável gerado em dist\PreencherJira.exe"
