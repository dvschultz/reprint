; Inno Setup 6.3+. Source paths are relative to this script.
[Setup]
AppId={{FB5501D9-C86C-43A3-AD92-88A03D84C9B0}
AppName=Reprint
AppVersion=0.1.0
DefaultDirName={localappdata}\Programs\Reprint
DefaultGroupName=Reprint
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.22000
WizardStyle=modern
SetupIconFile=..\build\windows\Reprint.ico
UninstallDisplayIcon={app}\Reprint.exe
OutputDir=..\dist
OutputBaseFilename=Reprint-Setup
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no

[Files]
Source: "..\dist\Reprint\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Reprint"; Filename: "{app}\Reprint.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\Reprint.exe"; Description: "Open Reprint"; Flags: postinstall nowait skipifsilent
