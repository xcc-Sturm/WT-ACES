param(
    [Parameter(Mandatory)]
    [string]$Path
)

$ErrorActionPreference = 'Stop'
$client = Get-Item -LiteralPath $Path
if ($client.PSIsContainer) { throw 'Expected a client executable file.' }

[pscustomobject]@{
    Path = $client.FullName
    FileVersion = $client.VersionInfo.FileVersion
    SizeBytes = $client.Length
    SHA256 = (Get-FileHash -LiteralPath $client.FullName -Algorithm SHA256).Hash
}
