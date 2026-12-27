@echo off
rem Doble clic en este archivo. Requiere Python 3.11 o superior (python.org) e Internet.
setlocal
cd /d "%~dp0\.."
py -3 -m venv .venv || goto :fail
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip || goto :fail
pip install -r requirements-dev.txt || goto :fail
python -m pytest -q || goto :fail
pyinstaller --noconfirm --clean --windowed --name ChordDetectorPro ^
  --icon "%CD%\packaging\icon.ico" --add-data "%CD%\web;web" ^
  --collect-all imageio_ffmpeg --collect-all reportlab ^
  --distpath dist --workpath build --specpath build run.py || goto :fail
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if exist "%ISCC%" (
  "%ISCC%" packaging\installer.iss || goto :fail
  echo Instalador creado en dist\
) else (
  echo Ejecutable creado en dist\ChordDetectorPro\ChordDetectorPro.exe
  echo Para crear el instalador, instale Inno Setup 6 y vuelva a ejecutar este archivo.
)
if not defined CI pause
exit /b 0
:fail
echo La compilacion ha fallado. Revise los mensajes anteriores.
if not defined CI pause
exit /b 1
