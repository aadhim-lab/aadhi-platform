; Aadhi Desktop installer: per-user, no administrator rights needed.
Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"

Name "Aadhi"
OutFile "${OUT_FILE}"
InstallDir "$LOCALAPPDATA\Programs\Aadhi"
InstallDirRegKey HKCU "Software\Aadhi" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText "Aadhi ${PRODUCT_VERSION}"
VIProductVersion "${PRODUCT_VERSION}.0"
VIAddVersionKey "ProductName" "Aadhi"
VIAddVersionKey "CompanyName" "Ekam Inno Labs Private Limited"
VIAddVersionKey "FileDescription" "Aadhi Setup"
VIAddVersionKey "FileVersion" "${PRODUCT_VERSION}"
VIAddVersionKey "ProductVersion" "${PRODUCT_VERSION}"
VIAddVersionKey "LegalCopyright" "Ekam Inno Labs Private Limited"

!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Aadhi"
!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Install Aadhi"
!define MUI_WELCOMEPAGE_TEXT "Aadhi is your AI workforce on your computer: chat, an AI-first browser, business agents, code tools and MCP connectors.$\r$\n$\r$\nSetup installs Aadhi for your Windows account. Administrator rights are not needed."
!define MUI_FINISHPAGE_RUN "$INSTDIR\Aadhi.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Launch Aadhi"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ; Close a running copy so files can be replaced during upgrades.
  nsExec::Exec 'taskkill /IM Aadhi.exe /F'
FunctionEnd

Section "Aadhi" Main
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  RMDir /r "$INSTDIR\resources\app"
  File /r "${APP_DIR}\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\Aadhi.lnk" "$INSTDIR\Aadhi.exe" "" "$INSTDIR\Aadhi.exe" 0
  CreateShortcut "$DESKTOP\Aadhi.lnk" "$INSTDIR\Aadhi.exe" "" "$INSTDIR\Aadhi.exe" 0
  WriteRegStr HKCU "Software\Aadhi" "InstallDir" "$INSTDIR"
  ; aadhi:// deep links
  WriteRegStr HKCU "Software\Classes\aadhi" "" "URL:Aadhi"
  WriteRegStr HKCU "Software\Classes\aadhi" "URL Protocol" ""
  WriteRegStr HKCU "Software\Classes\aadhi\DefaultIcon" "" "$INSTDIR\Aadhi.exe,0"
  WriteRegStr HKCU "Software\Classes\aadhi\shell\open\command" "" '"$INSTDIR\Aadhi.exe" "%1"'
  ; Installed apps entry
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "Aadhi"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "Ekam Inno Labs Private Limited"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${PRODUCT_VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\Aadhi.exe"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "URLInfoAbout" "https://aadhi.online"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "EstimatedSize" "$0"
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  nsExec::Exec 'taskkill /IM Aadhi.exe /F'
  Sleep 800
  RMDir /r "$INSTDIR\resources"
  RMDir /r "$INSTDIR\locales"
  Delete "$INSTDIR\*.*"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\Aadhi.lnk"
  Delete "$DESKTOP\Aadhi.lnk"
  DeleteRegKey HKCU "Software\Classes\aadhi"
  DeleteRegKey HKCU "Software\Aadhi"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
SectionEnd
