@echo off
setlocal
cd /d "%~dp0"
echo 15 independent local ordering checks with the MCP SDK. No Gemini calls.
python run.py --setup
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pytest tests/integration/test_phase3_mcp_server.py -k test_ordering_challenge -v
if errorlevel 1 goto failed
echo Local scenarios passed. Public deployment and official hidden tests are separate.
pause
exit /b 0
:failed
echo At least one step failed. Review the output above.
pause
exit /b 1
