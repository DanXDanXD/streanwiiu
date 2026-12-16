@echo off
setlocal
cd /d "%~dp0"

if not exist wiiu_stream_client.py (
  echo ERRO: wiiu_stream_client.py nao foi encontrado nesta pasta.
  echo Extraia o ZIP inteiro e execute o build_windows.bat de dentro da pasta extraida.
  pause
  exit /b 1
)

echo Instalando dependencias...
python -m pip install --upgrade Pillow pyinstaller
if errorlevel 1 goto erro

echo Gerando o executavel...
python -m PyInstaller --onefile --windowed --hidden-import PIL._tkinter_finder --name WiiUStreamClient wiiu_stream_client.py
if errorlevel 1 goto erro

echo.
echo Pronto: %~dp0dist\WiiUStreamClient.exe
pause
exit /b 0

:erro
echo.
echo ERRO: o build falhou. Veja as mensagens acima.
pause
exit /b 1
