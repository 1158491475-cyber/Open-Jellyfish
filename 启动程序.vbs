Set shell = CreateObject("Shell.Application")
Set fso = CreateObject("Scripting.FileSystemObject")
Dim workDir
workDir = fso.GetParentFolderName(WScript.ScriptFullName)

' 第一步：尝试直接启动Windows Terminal
On Error Resume Next
shell.ShellExecute "wt", "-d """ & workDir & """ python main.py", "", "runas", 1
If Err.Number = 0 Then WScript.Quit
Err.Clear
On Error GoTo 0

' 第二步：未检测到WT，在线安装
Dim installCmd
installCmd = "winget install --id Microsoft.WindowsTerminal -e --force"
shell.ShellExecute "powershell.exe", "-Command " & Chr(34) & installCmd & Chr(34), "", "runas", 1
WScript.Sleep 3000

' 第三步：安装完毕再次尝试启动WT
On Error Resume Next
shell.ShellExecute "wt", "-d """ & workDir & """ python main.py", "", "runas", 1
If Err.Number = 0 Then WScript.Quit
Err.Clear
On Error GoTo 0

' 第四步：兜底方案，PowerShell运行
Dim psCmd
psCmd = "Set-Location """ & workDir & """; python main.py"
shell.ShellExecute "powershell.exe", "-NoExit -Command " & Chr(34) & psCmd & Chr(34), "", "runas", 1