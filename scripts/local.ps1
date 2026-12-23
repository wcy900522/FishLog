param(
    [ValidateSet('start', 'stop', 'restart', 'status', 'logs', 'build', 'test')]
    [string]$Action = 'start'
)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
# Only the local env file may supply an optional weather proxy. An unset value
# must stay absent because HTTPX treats an empty proxy URL as invalid.
Remove-Item Env:WEATHER_HTTP_PROXY -ErrorAction SilentlyContinue

function Compose {
    & docker --context desktop-linux compose --project-name fishlog-local --env-file .env.local -f compose.local.yml @args
    if ($LASTEXITCODE -ne 0) { throw "FishLog docker compose failed ($LASTEXITCODE)." }
}

function New-Secret {
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return ([BitConverter]::ToString($bytes) -replace '-', '').ToLowerInvariant()
}

function Initialize-LocalFiles {
    if (-not (Test-Path -LiteralPath .env.local)) {
        @(
            'LOCAL_API_PORT=18120'
            "LOCAL_DB_PASSWORD=$(New-Secret)"
            "LOCAL_JWT_SECRET=$(New-Secret)"
            "LOCAL_ADMIN_PASSWORD=DevA9$(New-Secret)"
            "LOCAL_USER_PASSWORD=DevU9$(New-Secret)"
            'LOCAL_TIANDITU_BROWSER_KEY='
            'LOCAL_TIANDITU_SERVER_KEY='
            'LOCAL_TIANDITU_MAP_REVIEW_NUMBER='
            'LOCAL_WORLDTIDES_API_KEY='
            '# WEATHER_HTTP_PROXY=http://host.docker.internal:3128'
            'LOCAL_SMTP_HOST='
            'LOCAL_SMTP_PORT=587'
            'LOCAL_SMTP_USERNAME='
            'LOCAL_SMTP_PASSWORD='
            'LOCAL_SMTP_FROM='
            'LOCAL_SMTP_SECURITY=starttls'
            'LOCAL_WECHAT_APP_ID='
            'LOCAL_WECHAT_APP_SECRET='
            'LOCAL_WECHAT_REDIRECT_URI='
        ) | Set-Content -Encoding ASCII -LiteralPath .env.local
    }
    foreach ($directory in @('app/static/uploads', '.local-dev/uploads', '.local-dev/private-media')) {
        New-Item -ItemType Directory -Force -Path $directory | Out-Null
    }
    foreach ($file in @('.local-dev/tide_cache.sqlite', '.local-dev/weather-cache.sqlite')) {
        if (-not (Test-Path -LiteralPath $file)) {
            New-Item -ItemType File -Path $file | Out-Null
        }
    }
}

function Start-Local {
    Initialize-LocalFiles
    Compose up -d --wait db
    $image = & docker --context desktop-linux images --quiet fishlog-local-api:dev
    if ($LASTEXITCODE -ne 0) { throw 'Cannot list local Docker images.' }
    if (-not $image) { Compose build api }
    Compose run --rm --no-deps api alembic upgrade head
    Compose run --rm --no-deps api python -m scripts.seed_local
    Compose up -d --no-build --wait api
    Compose ps
}

switch ($Action) {
    'start' { Start-Local }
    'stop' { Compose stop }
    'restart' { Compose stop; Start-Local }
    'status' { Compose ps }
    'logs' { Compose logs --tail 100 api db }
    'build' { Initialize-LocalFiles; Compose build api }
    'test' {
        $fixtures = (Resolve-Path 'docs/product/fishing-spots/data').Path
        Compose run --rm --no-deps --volume "${fixtures}:/app/docs/product/fishing-spots/data:ro" api python -m unittest discover -s tests
    }
}
