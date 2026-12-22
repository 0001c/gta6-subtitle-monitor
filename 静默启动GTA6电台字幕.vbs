Set WshShell = CreateObject("WScript.Shell")
Set FSO = CreateObject("Scripting.FileSystemObject")
BaseDir = FSO.GetParentFolderName(WScript.ScriptFullName)
PyExe = BaseDir & "\GameSub\runtime\python.exe"
If Not FSO.FileExists(PyExe) Then
    PyExe = "pythonw.exe"
End If
Cmd = """" & PyExe & """ """ & BaseDir & "\main.py"" --exit-with-window"
WshShell.CurrentDirectory = BaseDir
WshShell.Run Cmd, 0, False
