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
echo 检查 RTX 30、40、50 系显卡、模型和 R2 引擎，首次准备可能联网安装独立依赖，保留主环境。请先关闭 ComfyUI。
"%PY%" -s -B -X utf8 "%~dp0prepare_studio.py" %*
if errorlevel 1 (
 echo 准备未通过，请先核对上方报错。
 pause
 exit /b 1
)
pause
