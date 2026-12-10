@echo off
REM ===================================================================
REM  MeshKleinerTool -- bequemer Start (Windows)
REM  Macht aus grossen KI-Meshes kleine, spiel-taugliche GLB/GLTF/OBJ.
REM  Blender muss installiert sein (Pfad unten ggf. anpassen).
REM ===================================================================
setlocal
chcp 65001 >nul
title MeshKleinerTool

REM --- Blender-Pfad (anpassen, falls woanders installiert) -----------
set "BLENDER=C:\Program Files\Blender Foundation\Blender 5.1\blender.exe"
if not exist "%BLENDER%" (
  echo [FEHLER] Blender nicht gefunden: "%BLENDER%"
  echo Bitte in dieser START.bat den Pfad BLENDER anpassen.
  pause
  exit /b 1
)

REM --- Interaktive Abfrage -------------------------------------------
echo.
echo ==================================================
echo   MeshKleinerTool  --  Meshes kleiner machen
echo ==================================================
echo.

set /p ORDNER=1. Ordner mit den Meshes (Vollpfad): 
if "%ORDNER%"=="" (echo Kein Ordner angegeben. & pause & exit /b 1)

echo.
echo   1 = humanoid  (Figuren / Menschen)
echo   2 = weapon    (Waffen)
echo   3 = armor     (Ruestung / Schalen)
echo   4 = humanoid_armor (Figur MIT Ruestung in einer Datei)
set /p PROFILNR=2. Profil waehlen [1-4, Standard 1]: 
if "%PROFILNR%"=="" set "PROFILNR=1"
if "%PROFILNR%"=="1" set "PROFIL=humanoid"
if "%PROFILNR%"=="2" set "PROFIL=weapon"
if "%PROFILNR%"=="3" set "PROFIL=armor"
if "%PROFILNR%"=="4" set "PROFIL=humanoid_armor"
if "%PROFIL%"=="" set "PROFIL=humanoid"

set /p ZIEL=3. Zielgroesse in KB [Standard 180]: 
if "%ZIEL%"=="" set "ZIEL=180"

set /p LODS=LODs erzeugen? (0=nein, 2=LOD1+LOD2) [Standard 0]: 
if "%LODS%"=="" set "LODS=0"

set /p PREV=Vorschau-PNGs rendern? (j/n) [Standard n]: 
set "PREVARG="
if /i "%PREV%"=="j" set "PREVARG=--preview"

set /p FBXQ=Zusaetzlich FBX schreiben? (j/n) [Standard n]: 
set "FBXARG="
if /i "%FBXQ%"=="j" set "FBXARG=--fbx"

set /p TROCK=Trockenlauf (nur anzeigen, nichts schreiben)? (j/n) [Standard n]: 
set "TROCKARG="
if /i "%TROCK%"=="j" set "TROCKARG=--trocken"

echo.
echo Starte Blender headless ...
set ARGS="%ORDNER%" --profil %PROFIL% --zielkb %ZIEL%
if not "%LODS%"=="0" set ARGS=%ARGS% --lods %LODS%
if defined PREVARG set ARGS=%ARGS% --preview
if defined FBXARG set ARGS=%ARGS% --fbx
if defined TROCKARG set ARGS=%ARGS% --trocken

set "PY=py"
where py >nul 2>nul
if errorlevel 1 set "PY=python"

%PY% "%~dp0meshopt_ordner.py" %ARGS%

echo.
echo FERTIG. (Ergebnis-Unterordner liegen im Quellordner.)
pause
