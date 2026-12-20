@echo off
cd /d "%~dp0"
python -m streamlit run app.py
if errorlevel 1 (
    echo.
    echo Could not start. Check that Python and the packages are installed:
    echo pip install streamlit google-genai pypdf pandas
    pause
)
