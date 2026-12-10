; Windows installer (Inno Setup 6). scripts/build.py passes AppVersion, SourceDir, OutputDir,
; IconFile and LicenseFile. Installs for the current user by default (no admin needed).

[Setup]
AppId={{6F3D7A52-4E1B-4C8E-9A2D-3B5C1D7E9F10}
AppName=Dawvas
AppVersion={#AppVersion}
AppVerName=Dawvas {#AppVersion}
AppPublisher=Dawvas
DefaultDirName={autopf}\Dawvas
DefaultGroupName=Dawvas
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir={#OutputDir}
OutputBaseFilename=Dawvas-{#AppVersion}-windows-setup
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\Dawvas.exe
LicenseFile={#LicenseFile}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesAssociations=yes

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Dawvas"; Filename: "{app}\Dawvas.exe"
Name: "{autodesktop}\Dawvas"; Filename: "{app}\Dawvas.exe"; Tasks: desktopicon

[Registry]
; .dawvas projects open in Dawvas with a double click
Root: HKA; Subkey: "Software\Classes\.dawvas"; ValueType: string; ValueName: ""; ValueData: "Dawvas.Projeto"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\Dawvas.Projeto"; ValueType: string; ValueName: ""; ValueData: "Projeto do Dawvas"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\Dawvas.Projeto\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\Dawvas.exe,0"
Root: HKA; Subkey: "Software\Classes\Dawvas.Projeto\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Dawvas.exe"" ""%1"""

[Run]
Filename: "{app}\Dawvas.exe"; Description: "{cm:LaunchProgram,Dawvas}"; Flags: nowait postinstall skipifsilent
