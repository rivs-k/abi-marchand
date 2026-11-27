@echo off
cd /d "%~dp0"
echo Lancement... > abi_log.txt
where python >> abi_log.txt 2>&1
python -c "import soundcard, soundfile, librosa, mss, scipy, winocr, PIL" >> abi_log.txt 2>&1 || (
  echo Installation des dependances, patiente...
  pip install -r requirements.txt >> abi_log.txt 2>&1
)
echo Laisse cette fenetre ouverte. Clic droit sur l encadre pour quitter.
set PYTHONIOENCODING=utf-8
python -u abi_son.py >> abi_log.txt 2>&1
echo Fin (code %errorlevel%) >> abi_log.txt
pause
