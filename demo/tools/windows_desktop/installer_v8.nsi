Unicode true
RequestExecutionLevel user
ManifestDPIAware true
Name "论衡 LunHeng V8.0"
OutFile "${SETUP}"
InstallDir "$LOCALAPPDATA\Programs\LunHeng-V8"
SetCompressor /SOLID zlib
ShowInstDetails nevershow
ShowUninstDetails nevershow
!include "MUI2.nsh"
!include "LogicLib.nsh"
!define PRODUCT_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\LunHeng.Desktop.V8"
!define MUI_ABORTWARNING
!define MUI_ICON "${ICONFILE}"
!define MUI_UNICON "${ICONFILE}"
!define MUI_WELCOMEPAGE_TITLE "安装论衡 LunHeng V8.0 桌面工作台"
!define MUI_WELCOMEPAGE_TEXT "在此电脑上核查科研稿件、定位逐字证据、执行多专家独立反证并追踪 9 态长期科研任务。$\r$\n$\r$\nV8.0 Round 4 独立安装至用户目录，与 V7.0.0 完全隔离；工作台与运行环境一同安装，首次启动可离线使用，卸载时保留全部用户科研数据。"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\论衡.exe"
!define MUI_FINISHPAGE_RUN_TEXT "打开论衡 V8.0 工作台"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

Function .onInit
  SetShellVarContext current
  ReadRegStr $0 HKCU "${PRODUCT_KEY}" "InstallLocation"
  ${If} $0 != ""
    IfSilent +2
    MessageBox MB_OK|MB_ICONINFORMATION "当前用户已安装论衡 V8.0。请先从 Windows 设置卸载旧版本，已有核查记录与项目数据库会保留。"
    Abort
  ${EndIf}
FunctionEnd

Section "论衡 V8.0 桌面工作台"
  ; An empty destination avoids overwriting user documents and makes file ownership explicit.
  IfFileExists "$INSTDIR\*.*" 0 empty
  FindFirst $0 $1 "$INSTDIR\*.*"
  files_loop:
    StrCmp $1 "" files_done
    StrCmp $1 "." files_next
    StrCmp $1 ".." files_next
    FindClose $0
    IfSilent +2
    MessageBox MB_ICONSTOP|MB_OK "此目录中已有文件。请重新运行安装程序并选择一个空目录。"
    SetErrorLevel 1
    Abort
  files_next:
    ClearErrors
    FindNext $0 $1
    IfErrors files_done files_loop
  files_done:
    FindClose $0
  empty:
  ; Reserved links must belong to this new V8 installation (separate from V7).
  IfFileExists "$DESKTOP\论衡工作台 V8.lnk" collision 0
  IfFileExists "$SMPROGRAMS\论衡工作台 V8\论衡 V8.lnk" collision 0
  IfFileExists "$SMPROGRAMS\论衡工作台 V8\卸载论衡 V8.lnk" collision proceed
  collision:
    IfSilent +2
    MessageBox MB_ICONSTOP|MB_OK "快捷方式名称已被占用。请先为现有同名快捷方式改名，再运行安装程序。"
    SetErrorLevel 1
    Abort
  proceed:
  SetOutPath "$INSTDIR"
  File /r "${APPDIR}\*"
  WriteUninstaller "$INSTDIR\卸载论衡-V8.exe"
  CreateDirectory "$SMPROGRAMS\论衡工作台 V8"
  CreateShortCut "$SMPROGRAMS\论衡工作台 V8\论衡 V8.lnk" "$INSTDIR\论衡.exe"
  CreateShortCut "$SMPROGRAMS\论衡工作台 V8\卸载论衡 V8.lnk" "$INSTDIR\卸载论衡-V8.exe"
  CreateShortCut "$DESKTOP\论衡工作台 V8.lnk" "$INSTDIR\论衡.exe"
  WriteRegStr HKCU "${PRODUCT_KEY}" "DisplayName" "论衡 LunHeng V8.0 (Round 4)"
  WriteRegStr HKCU "${PRODUCT_KEY}" "Publisher" "不爱吃冻梨队"
  WriteRegStr HKCU "${PRODUCT_KEY}" "DisplayIcon" "$INSTDIR\论衡.exe"
  WriteRegStr HKCU "${PRODUCT_KEY}" "DisplayVersion" "8.0.0-round4"
  WriteRegStr HKCU "${PRODUCT_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${PRODUCT_KEY}" "UninstallString" '$\"$INSTDIR\卸载论衡-V8.exe$\"'
  WriteRegDWORD HKCU "${PRODUCT_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${PRODUCT_KEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  ReadRegStr $0 HKCU "${PRODUCT_KEY}" "InstallLocation"
  StrCmp $0 "$INSTDIR" owned
    SetErrorLevel 1
    Abort
  owned:
  ClearErrors
  FileOpen $0 "$INSTDIR\论衡.exe" a
  IfErrors busy
  FileClose $0
  IfFileExists "$INSTDIR\LunHeng.exe" 0 available
  ClearErrors
  FileOpen $0 "$INSTDIR\LunHeng.exe" a
  IfErrors busy
  FileClose $0
  Goto available
  busy:
    IfSilent +2
    MessageBox MB_ICONSTOP|MB_OK "请关闭论衡 V8.0 工作台后再卸载。"
    SetErrorLevel 1
    Abort
  available:
  !include "${REMOVAL}"
  Delete "$DESKTOP\论衡工作台 V8.lnk"
  Delete "$SMPROGRAMS\论衡工作台 V8\论衡 V8.lnk"
  Delete "$SMPROGRAMS\论衡工作台 V8\卸载论衡 V8.lnk"
  RMDir "$SMPROGRAMS\论衡工作台 V8"
  DeleteRegKey HKCU "${PRODUCT_KEY}"
  Delete "$INSTDIR\卸载论衡-V8.exe"
  RMDir "$INSTDIR"
SectionEnd
