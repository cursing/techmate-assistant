Unicode true
!include MUI2.nsh
!define UNKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\TechMateAI"
Name "TechMate AI"
OutFile "${OUT}"
InstallDir "$LOCALAPPDATA\Programs\TechMate AI"
RequestExecutionLevel user
SetCompressor /SOLID lzma
!define MUI_ICON "app.ico"
!define MUI_UNICON "app.ico"
!define MUI_FINISHPAGE_RUN "$INSTDIR\TechMateAI.exe"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Greek"

!macro RequireClosed
  System::Call 'kernel32::OpenMutex(i 0x100000, i 0, t "TechMateAssistant") p .r0'
  ${If} $0 <> 0
    System::Call 'kernel32::CloseHandle(p r0)'
    MessageBox MB_ICONEXCLAMATION "Κλείσε πρώτα το TechMate AI (δεξί κλικ στο εικονίδιο κάτω δεξιά, Κλείσιμο)."
    Abort
  ${EndIf}
!macroend

Function .onInit
  !insertmacro RequireClosed
FunctionEnd

Function un.onInit
  !insertmacro RequireClosed
FunctionEnd

!macro Run command
  nsExec::ExecToLog '${command}'
  Pop $0
  ${If} $0 != 0
    MessageBox MB_ICONSTOP "Η εγκατάσταση απέτυχε. Έλεγξε το internet και τρέξε ξανά το Setup. Πάτα «Εμφάνιση λεπτομερειών» για το σφάλμα."
    Abort
  ${EndIf}
!macroend

Section
  SetOutPath "$INSTDIR"
  File /r "${STAGE}/*.*"
  WriteUninstaller "$INSTDIR\uninstall.exe"
  System::Call 'kernel32::SetEnvironmentVariable(t "UV_PYTHON_INSTALL_DIR", t "$INSTDIR\python")'
  System::Call 'kernel32::SetEnvironmentVariable(t "UV_CACHE_DIR", t "$INSTDIR\cache")'
  System::Call 'kernel32::SetEnvironmentVariable(t "UV_PYTHON_PREFERENCE", t "only-managed")'
  DetailPrint "Κατεβάζω την Python και τα απαραίτητα (μερικά λεπτά, θέλει internet)…"
  ${IfNot} ${FileExists} "$INSTDIR\.venv\Scripts\python.exe"
    !insertmacro Run '"$INSTDIR\uv.exe" venv --seed --python 3.12 "$INSTDIR\.venv"'
  ${EndIf}
  !insertmacro Run '"$INSTDIR\uv.exe" pip install --python "$INSTDIR\.venv\Scripts\python.exe" -r "$INSTDIR\requirements.txt"'
  ${If} ${FileExists} "$WINDIR\Sysnative\nvidia-smi.exe"
    !insertmacro Run '"$INSTDIR\uv.exe" pip install --python "$INSTDIR\.venv\Scripts\python.exe" -r "$INSTDIR\requirements-gpu.txt"'
  ${EndIf}
  RMDir /r "$INSTDIR\cache"
  CreateShortcut "$DESKTOP\TechMate AI.lnk" "$INSTDIR\TechMateAI.exe"
  CreateShortcut "$SMPROGRAMS\TechMate AI.lnk" "$INSTDIR\TechMateAI.exe"
  WriteRegStr HKCU "${UNKEY}" "DisplayName" "TechMate AI"
  WriteRegStr HKCU "${UNKEY}" "DisplayIcon" "$INSTDIR\TechMateAI.exe"
  WriteRegStr HKCU "${UNKEY}" "Publisher" "TechMate"
  WriteRegStr HKCU "${UNKEY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
SectionEnd

Section "Uninstall"
  Delete "$DESKTOP\TechMate AI.lnk"
  Delete "$SMPROGRAMS\TechMate AI.lnk"
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "TechMateAI"
  DeleteRegKey HKCU "${UNKEY}"
  RMDir /r "$INSTDIR"
SectionEnd
