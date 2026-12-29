@echo off
cd /d "%~dp0"
where py >nul 2>nul || (echo Python is missing. Install Python 3.12 from python.org and run this again. & pause & exit /b 1)
py -3.12 -m venv .venv 2>nul || py -m venv .venv || (pause & exit /b 1)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt || (echo Installation failed. & pause & exit /b 1)
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\TechMate AI.lnk');$s.TargetPath='%~dp0.venv\Scripts\pythonw.exe';$s.Arguments='start.pyw';$s.WorkingDirectory='%~dp0';$s.Save()"
echo Done. Start it with the "TechMate AI" icon on the desktop.
pause
