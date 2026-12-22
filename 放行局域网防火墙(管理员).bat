@echo off
chcp 65001 >nul
setlocal

net session >nul 2>&1
if errorlevel 1 (
    echo 正在请求管理员权限以放行局域网端口 18765...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

echo 正在添加 Windows 防火墙入站放行规则 (TCP 18765)...
netsh advfirewall firewall delete rule name="GTA6 Subtitle LAN 18765" >nul 2>&1
netsh advfirewall firewall add rule name="GTA6 Subtitle LAN 18765" dir=in action=allow protocol=TCP localport=18765 profile=private,domain,public

if errorlevel 1 (
    echo [失败] 防火墙规则添加失败，请手动检查 Windows 安全中心设置。
) else (
    echo [成功] 已放行局域网 TCP 18765 端口！现在同一 Wi-Fi 下的手机可以扫码打开字幕页。
)
pause
