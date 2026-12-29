Unicode true
Name "TechMate AI"
OutFile "${STAGE}/TechMateAI.exe"
Icon "app.ico"
SilentInstall silent
RequestExecutionLevel user
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "TechMate AI"
VIAddVersionKey "FileDescription" "TechMate AI"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "TechMate"
Section
  SetOutPath "$EXEDIR"
  Exec '"$EXEDIR\.venv\Scripts\pythonw.exe" "$EXEDIR\start.pyw"'
SectionEnd
