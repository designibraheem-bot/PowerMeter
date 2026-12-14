' يشغّل العداد بدون أي نافذة (الأيقونة جنب الساعة جزء منه)، وبيرجّعه لحاله إذا وقف لأي سبب غير إنك وقّفته.
' (لو العداد شغّال أصلاً بيطلع بهدوء)
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = root
dataDir = sh.ExpandEnvironmentStrings("%METER_DATA%")
If dataDir = "%METER_DATA%" Or dataDir = "" Then dataDir = root & "\data"
flag = dataDir & "\stopped.flag"
If fso.FileExists(flag) Then fso.DeleteFile flag, True

py = root & "\runtime\python\pythonw.exe"
If Not fso.FileExists(py) Then py = "pythonw"
cmd = """" & py & """ """ & root & "\app\meter.py"""

Do
  On Error Resume Next
  rc = sh.Run(cmd, 0, True)
  If Err.Number <> 0 Then WScript.Quit 1          ' بايثون مش موجود: شغّل INSTALL.bat
  On Error GoTo 0
  If rc = 3 Then WScript.Quit 0                   ' العداد شغّال أصلاً
  If fso.FileExists(flag) Then WScript.Quit 0     ' انوقف بقصد (من القائمة أو STOP.bat)
  WScript.Sleep 30000                             ' وقف لحاله: نرجّعه بعد 30 ثانية
Loop
