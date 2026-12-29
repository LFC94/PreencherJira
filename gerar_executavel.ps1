$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
pipenv run pyinstaller --onefile --windowed --name PreencherJira --specpath build interface.py
if ($LASTEXITCODE -ne 0) {
    throw "Falha ao gerar o executável."
}
Write-Host "Executável gerado em dist\PreencherJira.exe"
