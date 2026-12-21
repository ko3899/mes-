@echo off
chcp 65001 >nul
title MES工厂管家 - HTTPS启动

cd /d "%~dp0"

echo ========================================
echo   MES工厂管家 HTTPS 模式启动
echo ========================================
echo.

:: Production requires a strong SECRET_KEY
if "%SECRET_KEY%"=="" (
    echo [ERROR] SECRET_KEY environment variable is required in production.
    echo [提示] 设置方法: set SECRET_KEY=你的随机密钥
    pause
    exit /b 1
)
set MES_ENV=production

:: 证书缺失时由脚本自动调用 openssl 生成自签名证书
echo 启动 HTTPS 服务器(缺少证书时会自动生成自签名证书)...
python "%~dp0scripts\run_https.py"
if errorlevel 1 (
    echo [错误] HTTPS 启动失败，请查看上方日志。
)
pause
