@echo off
title Aether Cinema Studio v1.4.1 - Hardened Installer
python "%~dp0install_aether_cinema.py"
if %ERRORLEVEL% NEQ 0 (
    py "%~dp0install_aether_cinema.py"
)
