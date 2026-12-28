param([switch]$Release)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)
function Check-Exit {
    if ($LASTEXITCODE -ne 0) { throw "Build failed ($LASTEXITCODE)" }
}
function Sign-File($Path) {
    if (!$Release) { return }
    $cert = Get-Item "Cert:\CurrentUser\My\$env:SYZYGY_SIGNER"
    $result = Set-AuthenticodeSignature -FilePath $Path -Certificate $cert -HashAlgorithm SHA256 -TimestampServer $env:SYZYGY_TIMESTAMP
    if ($result.Status -ne 'Valid') { throw "Signature failed for $Path" }
}

New-Item -Force -ItemType Directory dist/ui | Out-Null
Copy-Item index.html,app.js,app.css,transport.js,projects.js dist/ui
python -m PyInstaller --noconfirm --clean --onedir --console --name engine `
    --add-data "templates/论文格式范例.tex:templates" `
    --add-data "examples/kerr_tidal_carter_agent_task.md:examples" `
    --add-data "examples/任务书范例.txt:examples" `
    --hidden-import paper --hidden-import literature desktop_entry.py
Check-Exit
Sign-File dist/engine/engine.exe
python -B packaging/smoke.py dist/engine/engine.exe
Check-Exit
Push-Location src-tauri
try {
    cargo test --locked
    Check-Exit
    cargo build --release --locked --features custom-protocol
    Check-Exit
    Sign-File target/release/syzygy.exe
    tauri.cmd bundle --bundles nsis
    Check-Exit
    $installers = Get-ChildItem target/release/bundle/nsis/*-setup.exe
    if (!$installers) { throw "Installer missing" }
    foreach ($installer in $installers) {
        Sign-File $installer.FullName
        $hash = (Get-FileHash $installer.FullName -Algorithm SHA256).Hash
        "$hash  $($installer.Name)" | Set-Content -Encoding ascii "$($installer.FullName).sha256"
    }
} finally { Pop-Location }
