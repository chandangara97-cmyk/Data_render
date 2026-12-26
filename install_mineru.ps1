$ErrorActionPreference = "Stop"
py -3.12 -m venv .venv
& .\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Write-Host "Downloading MinerU Standard models (first setup may need several GB and time)..."
mineru-kit models download --tier standard
mineru-kit models verify --tier standard
Write-Host "MinerU installation and model verification completed."
Write-Host "Run: .\.venv\Scripts\Activate.ps1; python portal_server.py"
