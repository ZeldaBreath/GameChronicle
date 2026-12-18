Option Explicit

Dim WshShell, fso, baseDir, pyw, py, spDir, batPath, args, i, q, cmd, envProc
Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

q = Chr(34)
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
pyw = baseDir & "\.venv\Scripts\pythonw.exe"
py = baseDir & "\.venv\Scripts\python.exe"
spDir = baseDir & "\.venv\Lib\site-packages"
batPath = baseDir & "\start_gamechronicle.bat"

args = ""
For i = 0 To WScript.Arguments.Count - 1
    args = args & " " & q & Replace(WScript.Arguments(i), q, q & q) & q
Next

Set envProc = WshShell.Environment("PROCESS")
envProc("PYTHONUTF8") = "1"
envProc("PYTHONIOENCODING") = "utf-8"
On Error Resume Next
envProc.Remove "PYTHONHOME"
envProc.Remove "PYTHONPATH"
WshShell.CurrentDirectory = baseDir
On Error GoTo 0

If (fso.FileExists(pyw) Or fso.FileExists(py)) _
   And fso.FolderExists(spDir & "\fastapi") _
   And fso.FolderExists(spDir & "\uvicorn") _
   And fso.FolderExists(spDir & "\PIL") _
   And fso.FolderExists(spDir & "\win32") _
   And fso.FolderExists(spDir & "\imageio_ffmpeg") _
   And fso.FolderExists(spDir & "\edge_tts") Then
    If Not fso.FileExists(pyw) Then
        pyw = py
    End If
    cmd = q & pyw & q & " " & q & baseDir & "\main.py" & q & args
    WshShell.Run cmd, 0, False
ElseIf fso.FileExists(batPath) Then
    cmd = "cmd.exe /c " & q & q & batPath & q & args & q
    WshShell.Run cmd, 1, False
Else
    MsgBox "GameChronicle virtual environment (.venv) is not initialized and start_gamechronicle.bat was not found." & vbCrLf & _
           "Please install Python 3.11+ and run start_gamechronicle.bat.", _
           vbExclamation, "GameChronicle"
End If
