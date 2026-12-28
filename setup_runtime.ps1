$ErrorActionPreference = 'Stop'
$runtime = Join-Path $PSScriptRoot '.runtime'
New-Item -ItemType Directory -Path $runtime -Force | Out-Null

function Get-VerifiedFile($Url, $Name, $ExpectedHash) {
    $target = Join-Path $runtime $Name
    if (-not (Test-Path -LiteralPath $target)) {
        $partial = "$target.download"
        curl.exe --fail --location --retry 2 --output $partial $Url
        if ($LASTEXITCODE -ne 0) {
            throw "Download failed: $Name"
        }
        if ((Get-FileHash -LiteralPath $partial).Hash -ne $ExpectedHash) {
            throw "Checksum does not match: $Name"
        }
        Move-Item -LiteralPath $partial -Destination $target
    }
    if ((Get-FileHash -LiteralPath $target).Hash -ne $ExpectedHash) {
        throw "Checksum does not match: $Name"
    }
    return $target
}

$llamaZip = 'llama-b13304-bin-win-vulkan-x64.zip'
$llamaUrl = "https://github.com/ggml-org/llama.cpp/releases/download/b13304/$llamaZip"
$llama = Get-VerifiedFile $llamaUrl $llamaZip 'D1921E88A33F0D43B6A81CFD2703CECB46FA418C3A126834A6BCF7314F21F1EF'
$binary = Join-Path $runtime 'llama\llama-server.exe'
if (-not (Test-Path -LiteralPath $binary)) {
    Expand-Archive -LiteralPath $llama -DestinationPath (Join-Path $runtime 'llama')
}

$weights = 'Qwen3-4B-Instruct-2507-Q4_K_M.gguf'
$modelUrl = "https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/a06e946bb6b655725eafa393f4a9745d460374c9/$weights"
$model = Get-VerifiedFile $modelUrl $weights '3605803B982CB64AEAD44F6C1B2AE36E3ACDB41D8E46C8A94C6533BC4C67E597'
Write-Output "Ready: $binary"
Write-Output "Ready: $model"
