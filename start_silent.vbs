Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
pyw = baseDir & "\.venv\Scripts\pythonw.exe"
If Not fso.FileExists(pyw) Then
    pyw = baseDir & "\.venv\Scripts\python.exe"
End If
WshShell.CurrentDirectory = baseDir
WshShell.Run """" & pyw & """ """ & baseDir & "\main.py""", 0, False
