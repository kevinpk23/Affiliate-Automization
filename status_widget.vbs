' Jalankan widget status tanpa jendela hitam (memakai pythonw dari venv proyek).
Dim sh, root
Set sh = CreateObject("WScript.Shell")
root = "C:\Users\user\.config\freebuff-desktop\local-projects\caf4113b-a3f8-417e-8262-612659156fc4"
sh.CurrentDirectory = root
sh.Run """" & root & "\.venv\Scripts\pythonw.exe"" """ & root & "\status_widget.py""", 0, False
