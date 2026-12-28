; The Windows setup program of the guest app. installers.py passes the /D values.

[Setup]
; Never change AppId: it is how an update finds the installed app.
AppId={{3F6A1C58-9B1E-4C47-A0D2-7E5B4C9A2D13}
AppName=Commander Guest
AppVersion={#Version}
AppPublisher=ChoiceZero
AppPublisherURL={#Repository}
VersionInfoVersion={#Numbers}
DefaultDirName={autopf}\Commander Guest
DisableProgramGroupPage=yes
; For this user, without administrator rights. The first page offers all users.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed={#Arch}
ArchitecturesInstallIn64BitMode={#Arch}
LicenseFile={#Root}\LICENSE
OutputDir={#OutputDir}
OutputBaseFilename={#OutputName}
UninstallDisplayIcon={app}\commander-guest.exe
WizardStyle=modern
SolidCompression=yes

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "ca"; MessagesFile: "compiler:Languages\Catalan.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "{#Source}"; DestDir: "{app}"; DestName: "commander-guest.exe"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Commander Guest"; Filename: "{app}\commander-guest.exe"
Name: "{autodesktop}\Commander Guest"; Filename: "{app}\commander-guest.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\commander-guest.exe"; Description: "{cm:LaunchProgram,Commander Guest}"; Flags: nowait postinstall skipifsilent

[Code]
// What "Start with this computer" wrote would point at a file that is gone. The portable app writes the same
// file, but under its own name, and keeps it.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Startup: String;
  Text: AnsiString;
begin
  Startup := ExpandConstant('{userstartup}\commander-guest.bat');
  if (CurUninstallStep = usPostUninstall) and LoadStringFromFile(Startup, Text)
    and (Pos('\commander-guest.exe', String(Text)) > 0) then
    DeleteFile(Startup);
end;
