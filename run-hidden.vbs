' يشغّل العداد بدون أي نافذة: أيقونة بجانب الساعة بتشغّل العداد وبترجّعه لحاله إذا وقف.
' (لو العداد شغّال أصلاً ما بيصير شي)
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = root
flag = root & "\data\stopped.flag"
If fso.FileExists(flag) Then fso.DeleteFile flag, True
sh.Run "powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File """ & root & "\app\tray.ps1""", 0, False
