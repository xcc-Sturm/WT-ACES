$ErrorActionPreference = "Stop"
$Py = "E:\WTX\.wtx\python\python.exe"
if (-not (Test-Path $Py)) {
    throw "WTX bundled Python not found at $Py"
}
& $Py "E:\GPT Work\wt-aces-server\tools\Build-AssetCatalog.py" @args
exit $LASTEXITCODE
