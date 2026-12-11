param([Parameter(Mandatory)][string]$HelperDll)

$ErrorActionPreference = 'Stop'
$assembly = [Reflection.Assembly]::LoadFrom((Resolve-Path -LiteralPath $HelperDll).ProviderPath)
$readerType = $assembly.GetType('RequestSnapshot', $true)
$reader = [Activator]::CreateInstance($readerType)
$read = $readerType.GetMethod('Read')

function Assert-Commands([string]$Text, [string]$Token, [string]$Expected) {
    $actual = @($read.Invoke($reader, @($Text, $Token))) -join ','
    if ($actual -cne $Expected) {
        throw "Expected [$Expected], got [$actual]"
    }
}

$burst = "abc123 sender-1 wp4100-d3e177d7`r`nabc123 sender-2 wp4400-e1f2efb1`r`n"
Assert-Commands $burst 'abc123' 'wp4100-d3e177d7,wp4400-e1f2efb1'
Assert-Commands $burst 'abc123' ''
Assert-Commands "${burst}abc123 sender-3 shot" 'abc123' ''
Assert-Commands "${burst}abc123 sender-3 shot`n" 'abc123' 'shot'
Assert-Commands "abc123 sender-4 shot`r`nabc456 sender-1 stop`r`n" 'abc456' 'stop'
Write-Host 'PASS: CRLF and LF requests, partial snapshots, token changes and deduplication'
