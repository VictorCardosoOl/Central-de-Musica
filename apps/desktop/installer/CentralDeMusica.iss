; Script do Instalador Windows — Central Studio Pro (Inno Setup 6+)
; Gera instalador por usuário (--onedir empacotado pelo build_exe.py) preservando ~/.central_de_musica e acervo musical.

#define MyAppName "Central Studio Pro"
#define MyAppVersion "7.0.0"
#define MyAppPublisher "Central Studio"
#define MyAppURL "https://github.com/VictorCardosoOl/Central-de-Musica"
#define MyAppExeName "CentralDeMusica.exe"

[Setup]
AppId={{8D6E7B42-4D9C-4E19-9A63-11C5E2D94F70}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/releases
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={localappdata}\Programs\CentralDeMusica
DefaultGroupName={#MyAppName}
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
OutputDir=..\..\..\dist\installer
OutputBaseFilename=CentralStudioPro_Setup_{#MyAppVersion}
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
SetupIconFile=..\..\..\assets\central_studio.ico
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "portuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\..\..\dist\CentralDeMusica\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Remove apenas artefatos temporários dentro da pasta de instalação, nunca toca em Músicas ou ~/.central_de_musica
Type: filesandordirs; Name: "{app}\_internal\__pycache__"
