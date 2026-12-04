Set shell = CreateObject("WScript.Shell")
Set fs = CreateObject("Scripting.FileSystemObject")
folder = fs.GetParentFolderName(WScript.ScriptFullName)
If Not fs.FileExists(folder & "\.venv-desktop\.monitor-deps") Then
    shell.Popup "Preparando o Monitor de quedas. A primeira abertura pode levar alguns minutos.", 4, "Monitor de quedas", 64
End If
shell.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -File """ & folder & "\iniciar-monitor.ps1""", 0, False
