# Windows PowerShell 5.1 / PowerShell 7, Windows x64
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$ModelPath,
    [string]$StagingRoot,
    [string]$CacheDir = (Join-Path $env:LOCALAPPDATA 'Caldera\Cache')
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$base = $PSScriptRoot
$model = Get-Item -LiteralPath $ModelPath
if ($model.PSIsContainer -or $model.Extension -ne '.basalt') { throw 'Indicare un modello .basalt esistente.' }
if ($StagingRoot) {
    $docs = [IO.Path]::GetFullPath($StagingRoot)
    $programs = $docs
} else {
    $docs = [Environment]::GetFolderPath('MyDocuments')
    $programs = Join-Path $env:LOCALAPPDATA 'Programs'
}
$engine = Join-Path $docs 'Basalt'
$app = Join-Path $programs 'Caldera'
$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
foreach ($path in @($engine, $app)) {
    if (Test-Path -LiteralPath $path) { throw "Cartella gia presente. Installazione annullata per proteggere i dati in $path" }
}
if (!(Test-Path -LiteralPath $csc)) { throw 'Compilatore .NET Framework x64 non trovato.' }
& py.exe -3.12 --version
if ($LASTEXITCODE) { throw 'Installare Python 3.12 con il launcher py.exe.' }

Add-Type -AssemblyName System.IO.Compression.FileSystem
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$cache = [IO.Directory]::CreateDirectory($CacheDir).FullName
$temp = [IO.Directory]::CreateDirectory((Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString()))).FullName
function Expand-VerifiedPackage($Name, $Url, $Sha) {
    $file = Join-Path $cache $Name
    if (!(Test-Path -LiteralPath $file)) {
        Write-Host "Download di $Name"
        $download = Join-Path $temp $Name
        Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $download
        if ((Get-FileHash -LiteralPath $download -Algorithm SHA256).Hash -ne $Sha) { throw "SHA256 non valido per $Name" }
        Copy-Item -LiteralPath $download -Destination $file
    }
    if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $Sha) { throw "Controllare la cache. SHA256 non valido per $file" }
    [IO.Compression.ZipFile]::ExtractToDirectory($file, (Join-Path $temp "$Name.dir"))
}
try {
    Expand-VerifiedPackage 'basalt-v0.10.0.zip' 'https://github.com/jesdga95/basalt/releases/download/v0.10.0/basalt-v0.10.0-windows-x64.zip' '4b73a23ae413702caa71bf60c27fcbc089a5cdb1756b135b4dc9d1ab848a19b6'
    Expand-VerifiedPackage 'webview2-1.0.4402.50.zip' 'https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/1.0.4402.50/microsoft.web.webview2.1.0.4402.50.nupkg' 'ce932a5fc2e49a050839434eec3d31f8ff0b7cb8e2ffcc79cb541b256f4b1f2b'
    $wv = "$temp\webview2-1.0.4402.50.zip.dir"
    $runtime = "$temp\basalt-v0.10.0.zip.dir\basalt-v0.10.0-windows-x64"
    $dest = [IO.Directory]::CreateDirectory("$temp\Caldera").FullName
    Copy-Item -LiteralPath "$wv\lib\net462\Microsoft.Web.WebView2.Core.dll","$wv\lib\net462\Microsoft.Web.WebView2.WinForms.dll","$wv\runtimes\win-x64\native\WebView2Loader.dll","$wv\LICENSE.txt","$wv\NOTICE.txt" -Destination $dest
    & $csc /nologo /target:winexe /platform:x64 /codepage:65001 "/win32icon:$base\desktop\Caldera.ico" "/win32manifest:$base\desktop\Caldera.manifest" "/out:$dest\Caldera.exe" /reference:System.Drawing.dll /reference:System.Windows.Forms.dll "/reference:$dest\Microsoft.Web.WebView2.Core.dll" "/reference:$dest\Microsoft.Web.WebView2.WinForms.dll" "$base\desktop\Caldera.cs"
    if ($LASTEXITCODE) { throw 'Compilazione di Caldera non riuscita.' }
    & py.exe -3.12 -c "import pathlib,tomllib,sys; p=pathlib.Path(sys.argv[1]); (p/'requirements.txt').write_text(chr(10).join(tomllib.loads((p/'pyproject.toml').read_text('utf8'))['project']['dependencies']),encoding='utf8')" $runtime
    if ($LASTEXITCODE) { throw 'Lettura delle dipendenze di Basalt non riuscita.' }
    & py.exe -3.12 -m pip install --disable-pip-version-check --only-binary=:all: --target "$temp\packages" -r "$runtime\requirements.txt"
    if ($LASTEXITCODE) { throw 'Installazione delle dipendenze Python non riuscita.' }
    Copy-Item -Path "$base\app\*.py","$base\app\chat-it.html" -Destination $runtime
    [void][IO.Directory]::CreateDirectory("$runtime\models")
    $entry = [ordered]@{alias='locale';model=$model.FullName;gpu='0';'max-context'=16384;'idle-unload'=600;'fit-max-tokens'=$true}
    if ($model.Name -match '^(qwen|inkling)') { $entry['kv']='int8' }
    if ($model.Name -match '^gemma') { $entry['kv']='fp8' }
    if ($model.Name -match '^qwen3\.8-27b') { $entry['spec']=0; $entry['max-context']=8192; $entry['vram-reserve-mib']=512 }
    if ($model.Name -match '^qwen(4|3\.8-fn)') { $entry['ple-io']='direct' }
    if ($model.Name -notmatch '^(ernie|gemma-4-12b)') { $entry['vision']='dynamic' }
    if ($model.Name -match '(nemochonk|mistral[-_. ]?5[-_. ]?nano)') {
        $entry['vision']='off'
        $entry['spec']=0
        $entry['ram-reserve-mib']=8192
        $entry['expert-cache']=280
        $entry['vram-reserve-mib']=1024
    }
    $config = [ordered]@{version=2;server=@{host='127.0.0.1';port=8088;lazy=$true};models=@($entry)}
    [IO.File]::WriteAllText("$runtime\chat.json", ($config | ConvertTo-Json -Depth 6))
    New-Item -ItemType Directory -Path $engine | Out-Null
    Copy-Item -Path "$runtime\*" -Destination $engine -Recurse
    & py.exe -3.12 -m venv --without-pip "$engine\.venv"
    if ($LASTEXITCODE) { throw 'Creazione ambiente Python non riuscita.' }
    Copy-Item -Path "$temp\packages\*" -Destination "$engine\.venv\Lib\site-packages" -Recurse
    New-Item -ItemType Directory -Path $app | Out-Null
    Copy-Item -Path "$dest\*" -Destination $app
    if (!$StagingRoot) {
        $shell = New-Object -ComObject WScript.Shell
        foreach ($folder in @('Programs','DesktopDirectory')) {
            $link = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath($folder)) 'Caldera.lnk'))
            $link.TargetPath = "$app\Caldera.exe"
            $link.WorkingDirectory = $app
            $link.IconLocation = "$app\Caldera.exe,0"
            $link.Save()
        }
    }
    Write-Host "Build completata in $app e $engine"
} finally {
    if ((Split-Path $temp -Parent) -eq [IO.Path]::GetTempPath().TrimEnd('\') -and (Split-Path $temp -Leaf) -match '^[0-9a-f-]{36}$') {
        Remove-Item -LiteralPath $temp -Recurse -Force
    }
}
