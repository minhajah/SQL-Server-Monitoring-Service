param([string]$Python = 'python')
$ErrorActionPreference = 'Stop'
& $Python -c "import sys,struct; print(sys.version); assert sys.version_info[:2]==(3,13) and struct.calcsize('P')==8"
if ($LASTEXITCODE -ne 0) { throw 'Python 3.13 x64 required' }
& $Python -m pip --version
if ($LASTEXITCODE -ne 0) { throw 'pip unavailable' }
$drivers = @(Get-OdbcDriver -Platform '64-bit' | Where-Object { $_.Name -in @('ODBC Driver 17 for SQL Server','ODBC Driver 18 for SQL Server') })
$drivers | Select-Object Name,Platform
if ($drivers.Count -eq 0) { throw 'Approved x64 ODBC driver missing' }
Write-Output 'Local prerequisites checked. No SQL connection attempted.'
