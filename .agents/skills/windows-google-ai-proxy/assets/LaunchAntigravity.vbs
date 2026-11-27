Option Explicit
Dim shell, procEnv, baseDir, exe, proxy, bypass, args, q
Set shell = CreateObject("WScript.Shell")
Set procEnv = shell.Environment("PROCESS")
If WScript.Arguments.Count <> 1 Then WScript.Quit 2
baseDir = procEnv("LOCALAPPDATA") & "\Programs\"
Select Case WScript.Arguments(0)
  Case "desktop"
    exe = baseDir & "antigravity\Antigravity.exe"
  Case "ide"
    exe = baseDir & "Antigravity IDE\Antigravity IDE.exe"
  Case Else
    WScript.Quit 2
End Select
proxy = "http://sys-proxy-rd-relay.byted.org:8118"
bypass = "localhost,127.0.0.1,::1,.byted.org,.bytedance.net,.bytedance.com"
If Len(procEnv("NO_PROXY")) > 0 Then bypass = bypass & "," & procEnv("NO_PROXY")
procEnv("HTTP_PROXY") = proxy
procEnv("HTTPS_PROXY") = proxy
procEnv("NO_PROXY") = bypass
q = Chr(34)
args = " --proxy-server=" & proxy & " --proxy-bypass-list=" & q & "<local>;*.byted.org;*.bytedance.net;*.bytedance.com" & q
shell.Run q & exe & q & args, 1, False