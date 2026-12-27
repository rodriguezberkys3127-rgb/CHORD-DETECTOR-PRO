[Setup]
AppId={{7C1B6E52-4D3A-4F0E-9B7E-CD9A1F2E5A10}
AppName=Chord Detector Pro
AppVersion=1.0.0
AppPublisher=Joseph Tineo
DefaultDirName={autopf}\Chord Detector Pro
DefaultGroupName=Chord Detector Pro
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=ChordDetectorPro-Setup-1.0.0
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\ChordDetectorPro.exe
Compression=lzma2
SolidCompression=yes

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear un icono en el escritorio"

[Files]
Source: "..\dist\ChordDetectorPro\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\examples\*"; DestDir: "{app}\ejemplos"; Flags: ignoreversion

[Icons]
Name: "{group}\Chord Detector Pro"; Filename: "{app}\ChordDetectorPro.exe"
Name: "{autodesktop}\Chord Detector Pro"; Filename: "{app}\ChordDetectorPro.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ChordDetectorPro.exe"; Description: "Abrir Chord Detector Pro"; Flags: nowait postinstall skipifsilent
