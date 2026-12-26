[Setup]
AppId=ChinaPony.AndroidBackup
AppName=Backup
AppMutex=ChinaPony.Backup.Installed
AppPublisher=China-Pony
AppPublisherURL=https://github.com/China-Pony/Backup
AppVersion={#ReleaseVersion}
DefaultDirName={localappdata}\Programs\China-Pony\Backup
DefaultGroupName=Backup
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
OutputDir={#Output}
OutputBaseFilename=Backup-v{#ReleaseVersion}-windows-x64-setup
Compression=lzma2
SolidCompression=yes
CloseApplications=no
RestartApplications=no
UninstallDisplayIcon={app}\Backup.exe
WizardStyle=modern
SetupIconFile=web\logo.ico

[Files]
Source: "{#Bundle}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Backup"; Filename: "{app}\Backup.exe"; WorkingDir: "{app}"

[Run]
Filename: "{app}\Backup.exe"; Description: "Launch Backup"; Flags: postinstall nowait skipifsilent
