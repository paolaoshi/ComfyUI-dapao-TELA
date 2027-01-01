@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PY=%~dp0..\..\..\..\python_dapao313\python.exe"
if not exist "%PY%" set "PY=%~dp0..\..\..\..\python_embeded\python.exe"
if not exist "%PY%" set "PY=%~dp0..\..\..\..\python_embedded\python.exe"
if not exist "%PY%" (
 echo 请先把 custom_nodes 合并至 RTX 30、40、50 系 Python 3.13 版整合包，再从合并后的位置运行。
 pause
 exit /b 1
)
echo 只检查 GPU、驱动和引擎文件，不下载或安装。
"%PY%" -s -B -X utf8 "%~dp0..\install.py" --check-gpu
set "RESULT=%errorlevel%"
pause
exit /b %RESULT%
