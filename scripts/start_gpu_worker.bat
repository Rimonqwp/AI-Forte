@echo off
chcp 65001 >nul
rem 谱芽岛 GPU 转录服务：在装有 RTX 4060 Ti 的 Windows 电脑上双击运行。
rem 第一次运行会在 %LOCALAPPDATA%\puyadao-workbench 建立 Python 环境（CUDA 版 torch，约 3 GB）
rem 并把 MuScriptor 权重复制到本机硬盘；之后每次打开只需几秒。
rem 运行后 Mac 上的转谱工作台就能选择“RTX 4060 Ti”来转录，结果自动传回 Mac。
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
rem pushd 也支持 \\192.168.50.4\... 这样的网络路径（会临时映射一个盘符）。
pushd "%~dp0.."
if errorlevel 1 goto no_folder

set "HOME_DIR=%LOCALAPPDATA%\puyadao-workbench"
set "VENV=%HOME_DIR%\gpu-venv"
set "PY=%VENV%\Scripts\python.exe"
set "MARK=%VENV%\installed-v3.txt"

where nvidia-smi >nul 2>nul
if errorlevel 1 echo [提示] 找不到 nvidia-smi，请确认已安装 NVIDIA 显卡驱动。
if not errorlevel 1 nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader

if exist "%MARK%" goto run
echo.
echo === 第一次运行：建立 Python 环境 ===
if exist "%PY%" goto install

where uv >nul 2>nul
if errorlevel 1 goto try_py
uv venv --seed --python 3.12 "%VENV%"
if not errorlevel 1 goto install

:try_py
where py >nul 2>nul
if errorlevel 1 goto try_python
py -3.12 -m venv "%VENV%"
if not errorlevel 1 goto install

:try_python
where python >nul 2>nul
if errorlevel 1 goto no_python
python -c "import sys; sys.exit(0 if (3, 11) <= sys.version_info[:2] <= (3, 14) else 1)"
if errorlevel 1 goto no_python
python -m venv "%VENV%"
if errorlevel 1 goto no_python

:install
"%PY%" -m pip install --upgrade pip
if errorlevel 1 goto install_failed
echo.
echo === 安装 CUDA 版 torch（下载约 3 GB，请耐心等候） ===
"%PY%" -m pip install torch==2.15.0 torchaudio==2.11.1 --index-url https://download.pytorch.org/whl/cu132
if errorlevel 1 goto install_failed
"%PY%" -m pip install -r requirements-gpu-worker.txt
if errorlevel 1 goto install_failed
echo ok> "%MARK%"

:run
echo.
"%PY%" -m workbench.gpu_worker
echo.
echo 转录服务已停止。
goto done

:no_python
echo.
echo [错误] 找不到 Python 3.11 到 3.14。请从 https://www.python.org/downloads/ 安装 Python 3.12，
echo 安装时勾选 "Add python.exe to PATH"，然后重新运行这个文件。
goto done

:install_failed
echo.
echo [错误] 安装依赖失败，请检查网络后重新运行；下次会从这一步继续。
goto done

:no_folder
echo [错误] 打不开项目文件夹 %~dp0..
goto finish

:done
popd
:finish
endlocal
pause
