; Live2D Suite 安装脚本（Inno Setup 6）
;
; 本地验证（推荐，在仓库根目录执行）：
;   uv run python script/release.py --dev --build installer -y
;
; 手动步骤：
;   uv run pyinstaller --noconfirm --clean live2d-studio.spec
;   uv run pyinstaller --noconfirm --clean live2d-pet.spec
;   uv run pyinstaller --noconfirm --clean live2d-wallpaper.spec
;   "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" /DMyAppVersion=1.0.0 script\installer.iss
;
; 产物：dist\installer\Live2D-Suite-<版本>-Setup.exe
; 注意：Inno 的相对路径以本文件所在目录（script）为基准，因此统一带 ProjectRoot。

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif

#ifndef PayloadFlavor
  #define PayloadFlavor ""
#endif

#define ProjectRoot ".."
#define AppName "Live2D Suite"
#define AppPublisher "Mrkinte"
#define StudioExe "Live2D Studio.exe"
#define PetExe "Live2D Pet.exe"
#define WallpaperExe "Live2D Wallpaper.exe"
#define AppId "{{8E5B9C1A-6E2F-4A11-9C0E-2E1F3A7D5B42}"

[Setup]
AppId={#AppId}
AppName={#AppName}
AppVersion={#MyAppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\Live2D Suite
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
MinVersion=10.0
OutputDir={#ProjectRoot}\dist\installer
OutputBaseFilename=Live2D-Suite-{#MyAppVersion}{#PayloadFlavor}-Setup
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile={#ProjectRoot}\assets\live2d-studio.ico
UninstallDisplayIcon={app}\Studio\{#StudioExe}
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务:"
Name: "pet"; Description: "安装 Live2D 桌宠"; GroupDescription: "组件:"; Flags: checkedonce
Name: "wallpaper"; Description: "安装 Live2D 壁纸"; GroupDescription: "组件:"; Flags: checkedonce
Name: "autostart"; Description: "开机自动启动已选择的组件"; GroupDescription: "附加任务:"

[Files]
Source: "{#ProjectRoot}\dist\Live2DStudio\*"; DestDir: "{app}\Studio"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#ProjectRoot}\dist\Live2DPet\*"; DestDir: "{app}\Pet"; Flags: ignoreversion recursesubdirs createallsubdirs; Tasks: pet
Source: "{#ProjectRoot}\dist\Live2DWallpaper\*"; DestDir: "{app}\Wallpaper"; Flags: ignoreversion recursesubdirs createallsubdirs; Tasks: wallpaper

[Icons]
Name: "{group}\Live2D Studio"; Filename: "{app}\Studio\{#StudioExe}"; WorkingDir: "{app}\Studio"
Name: "{group}\Live2D 桌宠"; Filename: "{app}\Pet\{#PetExe}"; WorkingDir: "{app}\Pet"; Tasks: pet
Name: "{group}\Live2D 壁纸"; Filename: "{app}\Wallpaper\{#WallpaperExe}"; WorkingDir: "{app}\Wallpaper"; Tasks: wallpaper
Name: "{autodesktop}\Live2D Studio"; Filename: "{app}\Studio\{#StudioExe}"; WorkingDir: "{app}\Studio"; Tasks: desktopicon
Name: "{autodesktop}\Live2D 桌宠"; Filename: "{app}\Pet\{#PetExe}"; WorkingDir: "{app}\Pet"; Tasks: pet; Check: WizardIsTaskSelected('desktopicon')
Name: "{autodesktop}\Live2D 壁纸"; Filename: "{app}\Wallpaper\{#WallpaperExe}"; WorkingDir: "{app}\Wallpaper"; Tasks: wallpaper; Check: WizardIsTaskSelected('desktopicon')

[Registry]
; 与桌宠菜单里的「开机自启」使用同一个值；卸载时由 [Code] 兜底清理
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; \
  ValueType: string; ValueName: "Live2D Pet"; \
  ValueData: """{app}\Pet\{#PetExe}"""; \
  Flags: uninsdeletevalue; \
  Check: WizardIsTaskSelected('autostart') and WizardIsTaskSelected('pet')

Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; \
  ValueType: string; ValueName: "Live2D Wallpaper"; \
  ValueData: """{app}\Wallpaper\{#WallpaperExe}"""; \
  Flags: uninsdeletevalue; \
  Check: WizardIsTaskSelected('autostart') and WizardIsTaskSelected('wallpaper')

[Run]
Filename: "{app}\Pet\{#PetExe}"; WorkingDir: "{app}\Pet"; Description: "启动 Live2D 桌宠"; Flags: nowait postinstall skipifsilent; Tasks: pet
Filename: "{app}\Wallpaper\{#WallpaperExe}"; WorkingDir: "{app}\Wallpaper"; Description: "启动 Live2D 壁纸"; Flags: nowait postinstall skipifsilent; Tasks: wallpaper
Filename: "{app}\Studio\{#StudioExe}"; WorkingDir: "{app}\Studio"; Description: "启动 Live2D Studio"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/IM ""{#PetExe}"" /F"; Flags: runhidden; RunOnceId: "StopLive2DPet"
Filename: "{sys}\taskkill.exe"; Parameters: "/IM ""{#WallpaperExe}"" /F"; Flags: runhidden; RunOnceId: "StopLive2DWallpaper"
Filename: "{sys}\taskkill.exe"; Parameters: "/IM ""{#StudioExe}"" /F"; Flags: runhidden; RunOnceId: "StopLive2DStudio"

[Code]
var
  RemoveResult: Boolean;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  { 用户可能在程序菜单里开启过自启，这里无条件清理同名值 }
  if CurUninstallStep = usPostUninstall then
  begin
    RemoveResult := RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'Live2D Pet');
    RemoveResult := RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'Live2D Wallpaper');
  end;
end;
