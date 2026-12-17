#ifndef ProjectRoot
#define ProjectRoot "."
#endif
#ifndef ProductVersion
#define ProductVersion "16"
#endif

[Setup]
AppId={{7B2B67A9-4AE3-4E19-AF41-3428DB6F7319}
AppName=DPrint
AppVersion={#ProductVersion}
AppPublisher=Docuprint
DefaultDirName={localappdata}\Programs\DPrint
DefaultGroupName=DPrint
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
OutputDir={#ProjectRoot}\dist
OutputBaseFilename=Instalador_DPrint
SetupIconFile={#ProjectRoot}\DPrint.ico
UninstallDisplayIcon={app}\DPrint.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na Área de Trabalho"; GroupDescription: "Atalhos:"

[Files]
Source: "{#ProjectRoot}\dist\DPrint_*.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectRoot}\dist\Abrir_DPrint.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectRoot}\DPrint.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectRoot}\DPrint.png"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#ProjectRoot}\ghostscript\*"; DestDir: "{app}\ghostscript"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\DPrint"; Filename: "{app}\Abrir_DPrint.exe"; IconFilename: "{app}\DPrint.ico"
Name: "{autodesktop}\DPrint"; Filename: "{app}\Abrir_DPrint.exe"; IconFilename: "{app}\DPrint.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\Abrir_DPrint.exe"; Description: "Abrir DPrint"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: files; Name: "{app}\DPrint_*.exe"
