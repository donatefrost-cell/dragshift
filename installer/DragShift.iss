#ifndef AppVersion
  #error AppVersion is required
#endif

[Setup]
AppId={{15642C37-49CA-4406-B67B-79BF8DE808CB}
AppName=DragShift
AppVersion={#AppVersion}
AppPublisher=DragShift
AppPublisherURL=https://github.com/donatefrost-cell/dragshift
DefaultDirName={localappdata}\Programs\DragShift
DisableDirPage=auto
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#OutputDir}
OutputBaseFilename=DragShift-Setup
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\DragShift.exe
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
RestartApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[CustomMessages]
en.AutoStart=Start DragShift when I sign in to Windows
ru.AutoStart=Запускать DragShift при входе в Windows

[Tasks]
Name: "autostart"; Description: "{cm:AutoStart}"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#BundleDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\DragShift"; Filename: "{app}\DragShift.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\DragShift"; Filename: "{app}\DragShift.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "DragShift"; ValueData: """{app}\DragShift.exe"" --watch"; Flags: uninsdeletevalue; Tasks: autostart
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "DragShift"; Flags: deletevalue uninsdeletevalue; Tasks: not autostart

[Run]
Filename: "{app}\DragShift.exe"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,DragShift}"; Flags: nowait postinstall skipifsilent
