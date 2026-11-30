# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

<#
Builds SHX Test App (ShxTestApp.exe: one file, no console) from shxtoolkit.app with PyInstaller, and a zip
to hand out. The zip holds the exe, README.txt and the licences (the SHX toolkit's, Python's and Tcl/Tk's,
which the exe contains): no fonts.

The exe gets a Windows version resource (product, description, version, copyright) from
version_info.txt; the version is shxtoolkit.__version__.

Usage:  powershell -NoProfile -File packaging\build_exe.ps1 [-Python <python.exe with PyInstaller>]
                    [-Out <folder>] [-Work <folder>] [-Company <name>] [-Copyright <text>]
Defaults: python from PATH, the exe and zip in dist\app, PyInstaller's work files and cache in build\pyinstaller.
#>
param([string]$Python = "python", [string]$Out = "", [string]$Work = "", [string]$Company = "Tibor Váncza",
      [string]$Copyright = "Copyright (c) 2026 Tibor Váncza")
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot                                   # packaging
$pythonDir = (Resolve-Path "$here\..").Path             # the folder holding shxtoolkit
if (-not $Out) { $Out = "$pythonDir\dist\app" }
if (-not $Work) { $Work = "$pythonDir\build\pyinstaller" }

# Keep PyInstaller's cache and Python's bytecode out of the user profile.
$env:PYINSTALLER_CONFIG_DIR = "$Work\config"
$env:PYTHONDONTWRITEBYTECODE = "1"

# The licences of what the exe contains: Python's (with the libraries it ships) and Tcl/Tk's.
$pythonHome = (& $Python -c "import sys; print(sys.base_prefix)").Trim()
$pythonLicence = "$pythonHome\LICENSE.txt"
$tkLicence = Get-ChildItem "$pythonHome\tcl\tk*\license.terms" -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not (Test-Path $pythonLicence)) { throw "Python's licence file was not found: $pythonLicence" }
if (-not $tkLicence) { throw "Tcl/Tk's licence file (license.terms) was not found under $pythonHome\tcl" }

# Version resource: x.y.z from shxtoolkit/__init__.py -> "x.y.z.0" and (x, y, z, 0).
$init = Get-Content "$pythonDir\shxtoolkit\__init__.py" -Raw
if ($init -notmatch '__version__\s*=\s*"(\d+)\.(\d+)\.(\d+)"') { throw "no __version__ in shxtoolkit/__init__.py" }
$parts = @($Matches[1], $Matches[2], $Matches[3], "0")
New-Item -ItemType Directory -Force $Work | Out-Null
$versionFile = "$Work\version_info.txt"
$text = (Get-Content "$here\version_info.txt" -Raw) -replace '(?m)^#.*\r?\n', ''
$text = $text.Replace("{version_tuple}", "($($parts -join ', '))").Replace("{version}", ($parts -join "."))
$text = $text.Replace("{company}", $Company.Replace("'", "")).Replace("{copyright}", $Copyright.Replace("'", ""))
[IO.File]::WriteAllText($versionFile, $text, (New-Object Text.UTF8Encoding $false))

$dist = "$Work\dist"
& $Python -m PyInstaller --noconfirm --clean --onefile --windowed --name ShxTestApp --optimize 2 `
    --version-file $versionFile --add-data "$pythonDir\shxtoolkit\codepages;shxtoolkit\codepages" `
    --paths $pythonDir --distpath $dist --workpath "$Work\build" --specpath $Work "$here\app_entry.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

New-Item -ItemType Directory -Force $Out | Out-Null
$folder = "$Out\ShxTestApp"
if (Test-Path $folder) { Remove-Item $folder -Recurse -Force }
New-Item -ItemType Directory -Force $folder | Out-Null
Copy-Item "$dist\ShxTestApp.exe" $folder
Copy-Item "$here\README-app.txt" "$folder\README.txt"
Copy-Item "$pythonDir\LICENSE" "$folder\LICENSE.txt"
Copy-Item $pythonLicence "$folder\LICENSE-Python.txt"
Copy-Item $tkLicence.FullName "$folder\LICENSE-Tcl-Tk.txt"
$zip = "$Out\ShxTestApp.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path $folder -DestinationPath $zip
Get-Item "$folder\ShxTestApp.exe", $zip | Select-Object Name, Length
