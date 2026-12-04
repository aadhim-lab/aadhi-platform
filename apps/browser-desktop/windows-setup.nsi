Unicode true
Name "AADHI Browser"
OutFile "AADHI-Browser-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\AADHI Browser"
RequestExecutionLevel user
SetCompressor zlib
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\AADHIBrowser"

Section
  SetShellVarContext current
  SetOutPath "$INSTDIR\app"
  File /r "preview\*"
  CreateShortcut "$SMPROGRAMS\AADHI Browser.lnk" "$INSTDIR\app\electron.exe"
  CreateShortcut "$DESKTOP\AADHI Browser.lnk" "$INSTDIR\app\electron.exe"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "AADHI Browser"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "AADHI"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${PRODUCT_VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\app\electron.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  ClearErrors
  RMDir /r "$INSTDIR\app"
  IfErrors 0 app_removed
    MessageBox MB_ICONEXCLAMATION|MB_OK "Close AADHI Browser before uninstalling." /SD IDOK
    SetErrorLevel 1
    Abort
  app_removed:
  Delete "$SMPROGRAMS\AADHI Browser.lnk"
  Delete "$DESKTOP\AADHI Browser.lnk"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
