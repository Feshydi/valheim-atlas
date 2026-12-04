@echo off
rem Builds dist\ValheimAtlas.exe. Needs: python -m pip install pyinstaller pywebview
cd /d "%~dp0"
python -m PyInstaller --noconfirm --clean --onefile --windowed --name ValheimAtlas ^
  --specpath build --icon "%~dp0atlas\web\icon.ico" --add-data "%~dp0atlas\web;atlas\web" ^
  --add-data "%~dp0atlas\locales;atlas\locales" --add-data "%~dp0atlas\themes;atlas\themes" map.py
