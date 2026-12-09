' Futbol SS Analiz Botu: pencere acmadan calistirir
Set sh = CreateObject("WScript.Shell")
sh.Run "cmd /c """ & sh.ExpandEnvironmentStrings("%USERPROFILE%") & "\kaya\futbol\futbol_ss.cmd""", 0, True
