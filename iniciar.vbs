' Jeito antigo de subir o Kyndo sem janela: liga backend e frontend escondidos
' (via WMI) e abre o navegador. Hoje o normal e usar o iniciar.bat.
' Atencao: aqui o backend sobe na porta 8000, nao na 8095 do iniciar.bat/parar.bat.
Dim fso, base
' pasta onde este script esta (raiz do projeto)
Set fso = CreateObject("Scripting.FileSystemObject")
base = fso.GetParentFolderName(WScript.ScriptFullName)

' configuracao de processo com janela escondida (ShowWindow = 0)
Dim wmi, startup, proc
Set wmi = GetObject("winmgmts:\\.\root\cimv2")
Set startup = wmi.Get("Win32_ProcessStartup").SpawnInstance_
startup.ShowWindow = 0

Set proc = wmi.Get("Win32_Process")

' sobe o backend (uvicorn), espera, sobe o frontend (vite), espera e abre o navegador
Dim pidBack, pidFront
proc.Create "cmd /c """ & base & "\backend\venv\Scripts\uvicorn.exe"" main:app --port 8000", base & "\backend", startup, pidBack
WScript.Sleep 4000
proc.Create "cmd /c """ & base & "\frontend\node_modules\.bin\vite"" --port 5176", base & "\frontend", startup, pidFront
WScript.Sleep 5000

WScript.CreateObject("WScript.Shell").Run "http://localhost:5176"
MsgBox "Kyndo iniciado!" & Chr(10) & "Backend: http://localhost:8000" & Chr(10) & "Frontend: http://localhost:5176" & Chr(10) & Chr(10) & "Para encerrar, use parar.bat", 64, "Kyndo"
