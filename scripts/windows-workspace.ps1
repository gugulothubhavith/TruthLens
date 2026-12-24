[CmdletBinding()]
param(
    [Parameter(Mandatory, Position = 0)]
    [ValidateSet('Setup', 'Menu', 'Run', 'Start-Docker', 'Stop-Docker', 'Remove-Docker', 'Stop', 'Status', 'Help')]
    [string] $Action,
    [ValidateSet('Auto', 'Docker', 'Local')]
    [string] $Mode = 'Auto',
    [ValidateRange(1024, 65535)]
    [int] $Port = 8000,
    [ValidateRange(1024, 65535)]
    [int] $SearchPort = 8081,
    [switch] $NoBrowser,
    [switch] $SkipAdmin
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$environmentFile = Join-Path $root '.env'
$logs = Join-Path $root 'logs'
$searchOrigin = "http://127.0.0.1:$SearchPort"
$python = Join-Path $root '.venv\Scripts\python.exe'
$explicitPort = $PSBoundParameters.ContainsKey('Port')
$baseCompose = @('compose', '--project-directory', $root, '-f', (Join-Path $root 'docker-compose.yml'))
$stackCompose = $baseCompose + @('-f', (Join-Path $root 'docker-compose.workspace.yml'))
$stackServices = @('workspace-worker', 'workspace', 'workspace-db', 'searchgrid', 'searchgrid-cache')
$shutdownServices = $stackServices + 'neo4j'
$activeContainerStates = @('running', 'restarting', 'paused')

function Invoke-WorkspaceCommand {
    param([string] $Program, [string[]] $Arguments, [string] $Failure)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Failure (exit code $LASTEXITCODE)" }
}

function New-WorkspaceSecret {
    $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $bytes = New-Object byte[] 32
        $random.GetBytes($bytes)
        [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
    } finally { $random.Dispose() }
}

function Initialize-WorkspaceEnvironment {
    param([string] $WorkspaceMode)
    $lines = if (Test-Path -LiteralPath $environmentFile) { [IO.File]::ReadAllText($environmentFile) } else { '' }
    $settings = @{}
    foreach ($line in ($lines -split '\r?\n')) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z_0-9]*)\s*=\s*(.*?)\s*$') {
            $settings[$Matches[1]] = $Matches[2].Trim('"', "'")
        }
    }
    $added = @()
    if (-not $settings.ContainsKey('TL_SEARCHGRID_SECRET') -and -not $env:TL_SEARCHGRID_SECRET) {
        $added += 'TL_SEARCHGRID_SECRET=' + (New-WorkspaceSecret)
    }
    if ($WorkspaceMode -eq 'Docker') {
        $password = if ($env:TL_WORKSPACE_DB_PASSWORD) { $env:TL_WORKSPACE_DB_PASSWORD } else { $settings['TL_WORKSPACE_DB_PASSWORD'] }
        $hasDatabaseUrl = $env:TL_WORKSPACE_INTERNAL_DATABASE_URL -or $settings['TL_WORKSPACE_INTERNAL_DATABASE_URL']
        if (-not $password) {
            if ($hasDatabaseUrl -or $settings.ContainsKey('TL_WORKSPACE_DB_PASSWORD')) {
                throw 'Set TL_WORKSPACE_DB_PASSWORD to match the existing PostgreSQL configuration.'
            }
            $password = New-WorkspaceSecret
            $added += "TL_WORKSPACE_DB_PASSWORD=$password"
        }
        if (-not $hasDatabaseUrl) {
            $encoded = [Uri]::EscapeDataString($password)
            $added += "TL_WORKSPACE_INTERNAL_DATABASE_URL=postgresql+psycopg://truthlens:$encoded@workspace-db:5432/truthlens"
        }
    }
    if ($added.Count -gt 0 -or -not (Test-Path -LiteralPath $environmentFile)) {
        $newline = [Environment]::NewLine
        [IO.File]::AppendAllText($environmentFile, ($newline + ($added -join $newline) + $newline), (New-Object Text.UTF8Encoding($false)))
    }
}

function Test-WorkspaceReady {
    param([string] $Origin)
    try {
        $status = Invoke-RestMethod -Uri "$origin/api/health" -TimeoutSec 2
        if ($status.status -ne 'healthy') { return $false }
        $docs = Invoke-RestMethod -Uri "$origin/openapi.json" -TimeoutSec 2
        return $docs.info.title -match '^TruthLens' -and $null -ne $docs.paths.'/api/workspace/session'
    } catch { return $false }
}

function Ensure-DockerEngine {
    if ($null -eq (Get-Command docker.exe -ErrorAction SilentlyContinue)) {
        throw 'Install Docker Desktop with its WSL 2 backend, then run Setup again.'
    }
    Invoke-WorkspaceCommand 'docker.exe' @('compose', 'version', '--short') 'Docker Compose is required'
    $engine = Get-DockerEngineType
    if (-not $engine) {
        Write-Host 'Waiting for the Docker engine...'
        & docker.exe desktop start --detach
        for ($attempt = 0; $attempt -lt 45; $attempt++) {
            Start-Sleep -Seconds 2
            $engine = Get-DockerEngineType
            if ($engine) { break }
        }
    }
    if ($engine -ne 'linux') { throw 'Start Docker Desktop and select Linux containers, then retry.' }
}

function Get-DockerEngineType {
    try {
        $result = & docker.exe info --format '{{.OSType}}' 2>$null
        if ($LASTEXITCODE -eq 0) { return $result }
    } catch { return $null }
}

function Test-LocalDependencies {
    if (-not (Test-Path -LiteralPath $python)) { return $false }
    try {
        & $python -c 'import argon2, fastapi, openai, PIL, psycopg, sqlalchemy, trafilatura, uvicorn' 2>$null
        return $LASTEXITCODE -eq 0
    } catch { return $false }
}

function Setup-LocalDependencies {
    if (-not (Test-Path -LiteralPath $python)) {
        Invoke-WorkspaceCommand 'python.exe' @('-m', 'venv', (Join-Path $root '.venv')) 'Could not create the Python virtual environment'
    }
    Invoke-WorkspaceCommand $python @('-m', 'pip', 'install', '-r', (Join-Path $backend 'requirements-workspace.txt')) 'Could not install Python dependencies'
    Invoke-WorkspaceCommand 'npm.cmd' @('ci', '--ignore-scripts', '--prefix', (Join-Path $root 'frontend')) 'Could not install TypeScript dependencies'
    Invoke-WorkspaceCommand 'npm.cmd' @('run', '--prefix', (Join-Path $root 'frontend'), 'build') 'Could not build the frontend'
}

function Enter-FirstAdministrator {
    param([string] $WorkspaceMode)
    if ($SkipAdmin) { return }
    if ($WorkspaceMode -eq 'Docker') {
        & docker.exe @stackCompose exec -T workspace python -m workspace.bootstrap --status
    } else { & $python -m workspace.bootstrap --status }
    if ($LASTEXITCODE -eq 0) { return }
    if ($LASTEXITCODE -ne 3) { throw 'Could not check administrator setup.' }
    $email = Read-Host 'First administrator email (leave blank to configure later)'
    if (-not $email.Trim()) { return }
    if ($WorkspaceMode -eq 'Docker') {
        Invoke-WorkspaceCommand 'docker.exe' ($stackCompose + @('exec', 'workspace', 'python', '-m', 'workspace.bootstrap', $email.Trim(), '--set-password')) 'Could not create the administrator'
    } else {
        Invoke-WorkspaceCommand $python @('-m', 'workspace.bootstrap', $email.Trim(), '--set-password') 'Could not create the administrator'
    }
}

function Get-LocalWorkspaceProcesses {
    $pattern = '(?i)-m\s+uvicorn\s+main:app\s+--host\s+127\.0\.0\.1\s+--port\s+(\d+)(?:\s|$)'
    $servers = Get-CimInstance Win32_Process -Filter "name='python.exe'" |
        Where-Object { $_.CommandLine -match $pattern }
    $parents = @($servers | Where-Object {
        $_.CommandLine.IndexOf($python, [StringComparison]::OrdinalIgnoreCase) -ge 0
    } | Select-Object -ExpandProperty ProcessId)
    foreach ($server in $servers) {
        if ($server.ProcessId -in $parents -or $server.ParentProcessId -in $parents) {
            $listenPort = [regex]::Match($server.CommandLine, $pattern).Groups[1].Value
            [pscustomobject]@{ Id = $server.ProcessId; ParentId = $server.ParentProcessId; Port = [int] $listenPort }
        }
    }
}

function Get-WorkspaceDockerProject {
    # Every launcher action runs from $root, where Compose reads the checkout's .env.
    $config = & docker.exe @stackCompose config --no-interpolate --format json
    if ($LASTEXITCODE -ne 0) { throw 'Could not resolve the TruthLens Compose project.' }
    $projectName = ($config | ConvertFrom-Json).name
    if (-not $projectName) { throw 'The TruthLens Compose project has no name.' }
    $projectName
}

function Get-WorkspaceContainers {
    param([string] $ProjectName)

    $rows = & docker.exe ps -a --no-trunc --filter 'label=com.docker.compose.project.working_dir' --format '{{json .}}'
    if ($LASTEXITCODE -ne 0) { throw 'Could not inspect the TruthLens containers.' }
    if (-not $rows) { return }
    $containers = @($rows | ConvertFrom-Json)
    $labelsById = @{}
    $labels = & docker.exe container inspect --format '{{.Id}}|{{json .Config.Labels}}' @($containers.ID)
    if ($LASTEXITCODE -ne 0) { throw 'Could not read the Compose project labels.' }
    foreach ($row in $labels) {
        $id, $json = $row -split '\|', 2
        $labelsById[$id] = ConvertFrom-Json $json
    }
    foreach ($container in $containers) {
        $label = $labelsById[$container.ID]
        $service = $label.'com.docker.compose.service'
        $directory = ([string] $label.'com.docker.compose.project.working_dir').Replace('/', '\').TrimEnd('\')
        $sameProject = $label.'com.docker.compose.project' -eq $ProjectName
        if ($service -in $shutdownServices -and ($sameProject -or $directory -ieq $root.TrimEnd('\'))) {
            [pscustomobject]@{ Id = $container.ID; Name = $container.Names; State = $container.State;
                Status = $container.Status; Ports = $container.Ports; Service = $service }
        }
    }
}

function Stop-WorkspaceContainers {
    param([switch] $RemoveContainers)

    if (-not (Get-DockerEngineType)) {
        throw 'Could not verify Docker shutdown. Start Docker Desktop and retry.'
    }
    $projectName = Get-WorkspaceDockerProject
    $containers = @(Get-WorkspaceContainers $projectName)
    $active = @($containers | Where-Object { $_.State -in $activeContainerStates })
    foreach ($service in $shutdownServices) {
        $instances = @($active | Where-Object Service -eq $service)
        if (-not $instances) { continue }
        $paused = @($instances | Where-Object State -eq 'paused' | Select-Object -ExpandProperty Id)
        if ($paused) {
            & docker.exe container unpause @paused
            if ($LASTEXITCODE -ne 0) { Write-Warning "Docker could not resume every paused $service container." }
        }
        $ids = @($instances.Id)
        Write-Host "Stopping $service..."
        & docker.exe container stop --timeout 20 @ids
        if ($LASTEXITCODE -ne 0) { Write-Warning "Docker reported an error while stopping $service." }
    }
    if ($active) {
        $containers = @(Get-WorkspaceContainers $projectName)
        $remaining = @($containers | Where-Object { $_.State -in $activeContainerStates })
        if ($remaining) {
            throw "TruthLens Docker containers still active: $($remaining.Name -join ', ')."
        }
    }

    if ($RemoveContainers) {
        if (-not $containers) {
            Write-Host 'There are no TruthLens Docker containers to remove.'
            return
        }
        Invoke-WorkspaceCommand 'docker.exe' (@('container', 'rm') + @($containers.Id)) `
            'Could not remove the stopped TruthLens Docker containers'
        if (@(Get-WorkspaceContainers $projectName).Count) {
            throw 'Some TruthLens Docker containers remain. Run run.bat status to check them.'
        }
        Write-Host 'TruthLens Docker containers removed. Images and database volumes are still available.'
    } elseif ($active) {
        Write-Host 'TruthLens Docker services stopped. Database files and volumes were preserved.'
    } else {
        Write-Host 'No TruthLens Docker containers are running. Stopped containers can still use downloaded images.'
    }
}

function Stop-LocalWorkspace {
    $servers = @(Get-LocalWorkspaceProcesses)
    if ($explicitPort) { $servers = @($servers | Where-Object Port -eq $Port) }
    if (-not $servers) {
        Write-Host 'No local TruthLens server is running for the requested scope.'
        return
    }
    # Stop the Python worker first, followed by the venv redirector if it is still present.
    foreach ($server in ($servers | Sort-Object { $_.ParentId -notin $servers.Id })) {
        try { Stop-Process -Id $server.Id -ErrorAction Stop }
        catch {
            if (Get-Process -Id $server.Id -ErrorAction SilentlyContinue) { throw }
        }
    }
    Write-Host 'Local TruthLens stopped.'
}

function Show-WorkspaceStatus {
    $ports = @(Get-LocalWorkspaceProcesses | Select-Object -ExpandProperty Port -Unique)
    if ($ports) {
        foreach ($localPort in $ports) {
            $localOrigin = "http://127.0.0.1:$localPort"
            $state = if (Test-WorkspaceReady $localOrigin) { 'ready' } else { 'starting or unreachable' }
            Write-Host "Local workspace $localOrigin ($state)"
        }
    } else { Write-Host 'Local workspace stopped.' }
    if (Get-DockerEngineType) {
        $containers = @(Get-WorkspaceContainers (Get-WorkspaceDockerProject))
        if ($containers) {
            $containers | Format-Table Service, Status, Ports -AutoSize | Out-Host
        } else { Write-Host 'No TruthLens Docker containers exist in this checkout.' }
    } else { Write-Host 'Docker engine unavailable.' }
}

function Start-Workspace {
    param([string] $Operation, [string] $WorkspaceMode)
    [IO.Directory]::CreateDirectory($logs) | Out-Null
    if ($WorkspaceMode -eq 'Auto') {
        $WorkspaceMode = if (Test-Path -LiteralPath (Join-Path $backend 'workspace.sqlite3')) { 'Local' } else { 'Docker' }
    }
    $activePort = $Port
    $localAtPort = @(Get-LocalWorkspaceProcesses | Where-Object Port -eq $Port)
    if ($WorkspaceMode -eq 'Docker' -and $localAtPort) {
        if ($explicitPort) { throw "Local TruthLens uses port $Port. Choose another -Port for Docker." }
        $activePort = if ($SearchPort -eq ($Port + 1)) { $Port + 2 } else { $Port + 1 }
        Write-Host "Local TruthLens is already using port $Port. Docker will use port $activePort."
    }
    if ($SearchPort -eq $activePort) { throw 'The workspace and SearchGrid each need a different port.' }
    $origin = "http://127.0.0.1:$activePort"
    $env:TL_WORKSPACE_PORT = [string] $activePort
    $env:TL_SEARCHGRID_PORT = [string] $SearchPort
    $env:TL_WORKSPACE_ORIGIN = $origin
    $env:TL_SEARCHGRID_PUBLIC_URL = "$searchOrigin/"
    Write-Host "TruthLens $Operation ($WorkspaceMode)"
    Ensure-DockerEngine
    Initialize-WorkspaceEnvironment $WorkspaceMode
    if ($WorkspaceMode -eq 'Docker') {
        $image = & docker.exe image ls --filter 'reference=truthlens-workspace:local' --quiet
        if ($LASTEXITCODE -ne 0) { throw 'Could not inspect the TruthLens image.' }
        if ($Operation -eq 'Setup' -or -not $image) {
            Invoke-WorkspaceCommand 'docker.exe' ($stackCompose + @('build', 'workspace')) 'Could not build the TruthLens image'
        }
        Invoke-WorkspaceCommand 'docker.exe' ($stackCompose + @('up', '-d', '--no-build', '--wait', '--wait-timeout', '180') +
            $stackServices) 'The Docker stack could not start'
        if ($Operation -eq 'Setup') { Enter-FirstAdministrator $WorkspaceMode }
    } else {
        if (-not $localAtPort -and (Get-NetTCPConnection -LocalPort $activePort -State Listen -ErrorAction SilentlyContinue)) {
            throw "Port $activePort is already in use. Choose another -Port for local TruthLens."
        }
        if ($Operation -eq 'Setup' -or (-not (Test-WorkspaceReady $origin) -and -not (Test-LocalDependencies))) {
            Setup-LocalDependencies
        }
        $previousOrphanSetting = $env:COMPOSE_IGNORE_ORPHANS
        $env:COMPOSE_IGNORE_ORPHANS = 'true'
        try {
            Invoke-WorkspaceCommand 'docker.exe' ($baseCompose + @('up', '-d', '--wait', '--wait-timeout', '100', 'searchgrid')) 'SearchGrid could not start'
        } finally { $env:COMPOSE_IGNORE_ORPHANS = $previousOrphanSetting }
        $env:TL_SEARCHGRID_URL = $searchOrigin
        $env:TL_SEARCHGRID_ENABLED = '1'
        $env:TL_WORKSPACE_EMBEDDED_WORKER = '1'
        $env:TL_LEGACY_LOCAL_API = '0'
        Push-Location -LiteralPath $backend
        try {
            if (-not (Test-WorkspaceReady $origin)) {
                if (-not $localAtPort) {
                    $launch = @{
                        FilePath = $python
                        ArgumentList = @('-m', 'uvicorn', 'main:app', '--host', '127.0.0.1', '--port', "$activePort")
                        WorkingDirectory = $backend
                        WindowStyle = 'Hidden'
                        PassThru = $true
                        RedirectStandardOutput = Join-Path $logs "workspace-$activePort.out.log"
                        RedirectStandardError = Join-Path $logs "workspace-$activePort.err.log"
                    }
                    $process = Start-Process @launch
                }
                for ($attempt = 0; $attempt -lt 40 -and -not (Test-WorkspaceReady $origin); $attempt++) {
                    if ($process -and $process.HasExited) { throw "The workspace exited during startup. See logs/workspace-$activePort.err.log." }
                    Start-Sleep -Milliseconds 500
                }
            }
            if ($Operation -eq 'Setup') { Enter-FirstAdministrator $WorkspaceMode }
        } finally { Pop-Location }
    }
    if (-not (Test-WorkspaceReady $origin)) { throw "TruthLens did not respond at $origin." }
    Write-Host "TruthLens is ready at $origin"
    if ($Operation -eq 'Run' -and -not $NoBrowser) { Start-Process -FilePath $origin }
}

function Show-LauncherHelp {
    @"
run.bat                 Open the interactive launcher.
run.bat run             Start the complete workspace and open the default browser.
run.bat start-docker    Start the complete Docker stack with no browser.
run.bat stop-docker     Stop this checkout's Docker services.
run.bat remove-docker   Stop and remove this checkout's Docker containers. Keep images and volumes.
run.bat stop            Stop local TruthLens and this checkout's Docker services.
run.bat status          Show local and Docker service status.

Options
  -Mode Auto|Local|Docker  Choose the workspace runtime for run (default Auto).
  -Port <port>             Choose the workspace port (default 8000).
                           For stop, limit local shutdown to this port.
  -SearchPort <port>       Choose the SearchGrid port (default 8081).
  -NoBrowser               Start without opening a browser.
"@ | Write-Host
}

function Invoke-LauncherAction {
    param([string] $Command, [string] $WorkspaceMode)
    switch ($Command) {
        'Setup' { Start-Workspace 'Setup' $WorkspaceMode }
        'Run' { Start-Workspace 'Run' $WorkspaceMode }
        'Start-Docker' { Start-Workspace 'Start-Docker' 'Docker' }
        'Stop-Docker' { Stop-WorkspaceContainers }
        'Remove-Docker' { Stop-WorkspaceContainers -RemoveContainers }
        'Stop' {
            try { Stop-LocalWorkspace }
            finally { Stop-WorkspaceContainers }
        }
        'Status' { Show-WorkspaceStatus }
        'Help' { Show-LauncherHelp }
    }
}

Set-Location -LiteralPath $root
if ($Action -eq 'Menu') {
    do {
        Write-Host @"

TruthLens launcher
  1. Complete run and open browser (automatic mode)
  2. Complete Docker run and open browser
  3. Start Docker containers
  4. Stop Docker containers
  5. Complete stop
  6. Status
  7. Stop and remove Docker containers (keep images and volumes)
  0. Exit
"@
        if ([Console]::IsInputRedirected) {
            $choice = [Console]::ReadLine()
            if ($null -eq $choice) { exit 0 }
        } else { $choice = Read-Host 'Choose an action' }
        try {
            switch ($choice) {
                '0' { exit 0 }
                '1' { Invoke-LauncherAction 'Run' $Mode; exit 0 }
                '2' { Invoke-LauncherAction 'Run' 'Docker'; exit 0 }
                '3' { Invoke-LauncherAction 'Start-Docker' 'Docker' }
                '4' { Invoke-LauncherAction 'Stop-Docker' $Mode }
                '5' { Invoke-LauncherAction 'Stop' $Mode }
                '6' { Invoke-LauncherAction 'Status' $Mode }
                '7' { Invoke-LauncherAction 'Remove-Docker' $Mode }
                default { Write-Host 'Choose a number from the menu.' }
            }
        } catch { Write-Host $_.Exception.Message -ForegroundColor Red }
    } while ($true)
}

try {
    [IO.Directory]::CreateDirectory($logs) | Out-Null
    Invoke-LauncherAction $Action $Mode
    exit 0
} catch {
    $message = $_.Exception.Message
    Write-Host $message -ForegroundColor Red
    if ($Action -eq 'Run' -and -not $NoBrowser) {
        $failurePage = Join-Path $logs 'launch-error.html'
        $encodedMessage = [System.Net.WebUtility]::HtmlEncode($message)
        [IO.File]::WriteAllText($failurePage, "<!doctype html><meta charset=utf-8><title>TruthLens startup</title><h1>TruthLens could not start</h1><p>$encodedMessage</p><p>Run setup.bat to check prerequisites and configuration.</p>")
        Start-Process -FilePath $failurePage
    }
    exit 1
}
