@echo off
setlocal EnableExtensions
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONHOME="
set "PYTHONPATH="

pushd "%~dp0" >nul 2>&1
if errorlevel 1 (
    echo [GameChronicle] Error: Failed to switch to application directory.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" goto :bootstrap
if not exist ".venv\Lib\site-packages\fastapi" goto :install_deps
if not exist ".venv\Lib\site-packages\uvicorn" goto :install_deps
if not exist ".venv\Lib\site-packages\PIL" goto :install_deps
if not exist ".venv\Lib\site-packages\win32" goto :install_deps
if not exist ".venv\Lib\site-packages\imageio_ffmpeg" goto :install_deps
if not exist ".venv\Lib\site-packages\edge_tts" goto :install_deps
goto :extract_voice_pack

:bootstrap
echo ============================================================
echo   GameChronicle - First-Run Setup / 首次运行环境初始化
echo ============================================================
echo.
call :find_python
if errorlevel 1 (
    echo [GameChronicle] 未检测到可用的 Python 3.10+ 运行环境！
    echo [GameChronicle] Python 3.10+ ^(recommended 3.11+^) was not found.
    echo.
    echo 请先前往官网下载安装 Python 3.11+：
    echo   https://www.python.org/downloads/
    echo 安装时请务必勾选 "Add python.exe to PATH"，完成后重新双击本脚本。
    echo.
    popd
    pause
    exit /b 1
)
echo [GameChronicle] 正在创建独立虚拟环境 ^(.venv^)...
if defined GC_PY_ARG (
    "%GC_PY_EXE%" %GC_PY_ARG% -m venv ".venv"
) else (
    "%GC_PY_EXE%" -m venv ".venv"
)
if errorlevel 1 (
    echo.
    echo [GameChronicle] 创建虚拟环境失败，请检查当前目录写入权限或重新安装 Python。
    popd
    pause
    exit /b 1
)

:install_deps
if not exist "requirements.txt" (
    echo [GameChronicle] 错误：未找到 requirements.txt，请确认 Release 压缩包已完整解压。
    popd
    pause
    exit /b 1
)
echo [GameChronicle] 正在安装运行依赖 ^(requirements.txt^)，首次启动约需 1~3 分钟...
".venv\Scripts\python.exe" -m pip install -r "requirements.txt" --disable-pip-version-check
if errorlevel 1 (
    echo.
    echo [GameChronicle] 官方 PyPI 下载失败，正在自动切换清华镜像源重试...
    ".venv\Scripts\python.exe" -m pip install -r "requirements.txt" -i https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host pypi.tuna.tsinghua.edu.cn --disable-pip-version-check
    if errorlevel 1 (
        echo.
        echo [GameChronicle] 依赖安装失败，请检查网络连接或代理设置后重试。
        echo [GameChronicle] Dependency installation failed. Please check your network and retry.
        popd
        pause
        exit /b 1
    )
)

:extract_voice_pack
if exist "data\rinne_voice_pack\static\zh\line_1051.ogg" if exist "data\rinne_voice_pack\static\ja\line_1051.ogg" goto :launch
".venv\Scripts\python.exe" -c "from app.rinne_voice_baker import auto_extract_local_voice_pack_if_needed; auto_extract_local_voice_pack_if_needed(verbose=True)"

:launch
echo Starting GameChronicle with console output ^(http://127.0.0.1:18765^)...
".venv\Scripts\python.exe" "main.py" %*
set "GC_EXIT=%ERRORLEVEL%"
if not "%GC_EXIT%"=="0" (
    echo.
    echo [GameChronicle] Exited with code %GC_EXIT%.
)
popd
pause
exit /b %GC_EXIT%

:find_python
set "GC_PY_EXE="
set "GC_PY_ARG="
for %%V in (3.14 3.13 3.12 3.11 3.10 3) do (
    py -%%V -c "import sys, venv; raise SystemExit(0 if sys.version_info >= (3, 10) else 2)" >nul 2>&1
    if not errorlevel 1 (
        set "GC_PY_EXE=py"
        set "GC_PY_ARG=-%%V"
        exit /b 0
    )
)
for %%C in (python python3) do (
    %%C -c "import sys, venv; raise SystemExit(0 if sys.version_info >= (3, 10) else 2)" >nul 2>&1
    if not errorlevel 1 (
        set "GC_PY_EXE=%%C"
        exit /b 0
    )
)
for %%P in (
    "%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
    "%ProgramFiles%\Python314\python.exe"
    "%ProgramFiles%\Python313\python.exe"
    "%ProgramFiles%\Python312\python.exe"
    "%ProgramFiles%\Python311\python.exe"
    "%ProgramFiles%\Python310\python.exe"
    "%SystemDrive%\Python314\python.exe"
    "%SystemDrive%\Python313\python.exe"
    "%SystemDrive%\Python312\python.exe"
    "%SystemDrive%\Python311\python.exe"
    "%SystemDrive%\Python310\python.exe"
) do (
    if exist "%%~P" (
        "%%~P" -c "import sys, venv; raise SystemExit(0 if sys.version_info >= (3, 10) else 2)" >nul 2>&1
        if not errorlevel 1 (
            set "GC_PY_EXE=%%~P"
            exit /b 0
        )
    )
)
exit /b 1
