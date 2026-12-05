; Inno Setup script for APPLN.  ISCC /DAppVersion=0.1.0 packaging\installer.iss
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{6C1F5A7E-3B7D-4C55-9D3E-5A0F4A1A9E21}
AppName=APPLN
AppVersion={#AppVersion}
AppVerName=APPLN {#AppVersion}
AppPublisher=carver.click
DefaultDirName={localappdata}\Programs\APPLN
DefaultGroupName=APPLN
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=APPLN-Setup
SetupIconFile=appln.ico
UninstallDisplayIcon={app}\APPLN.exe
UninstallDisplayName=APPLN
Compression=lzma2/ultra64
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=classic
MinVersion=10.0

[Files]
Source: "..\dist\APPLN\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; AppUserModelID lets Windows show APPLN's alert notifications under its own name.
Name: "{group}\APPLN"; Filename: "{app}\APPLN.exe"; AppUserModelID: "Carver.APPLN"
Name: "{group}\Uninstall APPLN"; Filename: "{uninstallexe}"
Name: "{userdesktop}\APPLN"; Filename: "{app}\APPLN.exe"; AppUserModelID: "Carver.APPLN"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Run]
Filename: "{app}\APPLN.exe"; Description: "Start APPLN"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
