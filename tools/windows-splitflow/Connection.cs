using System.Diagnostics;
using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text.Json;
using Microsoft.Win32;

namespace SplitFlow;

internal sealed record Settings(string Profile, string Host, string[] Pins, string PlinkHash, string SingBoxHash);

internal sealed class Connection : IDisposable
{
    internal static readonly string Root = AppContext.BaseDirectory;
    internal static readonly string Local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
    internal static readonly string Sg = Path.Combine(Local, "SGDevBox");
    internal const int ForwardPort = 17891, AppPort = 17892;
    internal const string Proxy = "http://127.0.0.1:17892";
    internal static readonly string[] Domains = [
        "google.com", "googleapis.com", "googleusercontent.com", "gstatic.com", "antigravity.google",
        "chatgpt.com", "openai.com", "oaistatic.com", "oaiusercontent.com"
    ];
    private Process? ssh, gateway;
    private readonly ChildJob job = new();
    internal bool Alive => ssh is { HasExited: false } && gateway is { HasExited: false };
    internal bool Started => ssh != null || gateway != null;
    internal string Step { get; private set; } = "未连接";

    private static void CheckHash(string file, string expected)
    {
        using var stream = File.OpenRead(file);
        if (!Convert.ToHexString(SHA256.HashData(stream)).Equals(expected, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("程序校验失败");
    }

    internal static ProcessStartInfo Kerberos(string name)
    {
        var bin = Path.Combine(Sg, @"Kfw\Kerberos\bin");
        var info = new ProcessStartInfo(Path.Combine(bin, name)) { UseShellExecute = false, WorkingDirectory = bin };
        info.Environment["KRB5_CONFIG"] = Path.Combine(Sg, "krb5.ini");
        info.Environment["KRB5CCNAME"] = "FILE:" + Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), @".ssh\sg-devbox-krb5cc");
        info.Environment["PATH"] = bin + ";" + info.Environment["PATH"];
        return info;
    }

    internal static bool SignedIn()
    {
        var info = Kerberos("klist.exe");
        info.CreateNoWindow = true;
        info.ArgumentList.Add("-s");
        using var check = Process.Start(info)!;
        return check.WaitForExit(4000) && check.ExitCode == 0;
    }

    internal static async Task<bool> RenewTicket()
    {
        // Only renew the dedicated cache. Never request a password or disturb the live SSH session.
        var info = Kerberos("kinit.exe");
        info.ArgumentList.Add("-R");
        info.CreateNoWindow = true;
        info.RedirectStandardInput = true;
        info.RedirectStandardError = true;
        using var process = Process.Start(info)!;
        process.StandardInput.Close();
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(20));
        try { await process.WaitForExitAsync(timeout.Token); }
        catch (OperationCanceledException)
        {
            if (!process.HasExited) process.Kill();
            return false;
        }
        return process.ExitCode == 0;
    }

    private static void CheckPort(int port)
    {
        using var socket = new Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp);
        socket.ExclusiveAddressUse = true;
        socket.Bind(new IPEndPoint(IPAddress.Loopback, port));
    }

    private static async Task WaitForListener(Process child, int port, CancellationToken token)
    {
        for (int i = 0; i < 75; i++)
        {
            token.ThrowIfCancellationRequested();
            if (child.HasExited) throw new InvalidOperationException("子进程已退出");
            if (ChildJob.OwnsLoopback(child.Id, port)) return;
            await Task.Delay(200, token);
        }
        throw new TimeoutException();
    }

    private Process StartChild(ProcessStartInfo info)
    {
        info.UseShellExecute = false;
        info.CreateNoWindow = true;
        info.WorkingDirectory = Root;
        info.RedirectStandardInput = true;
        info.RedirectStandardError = true;
        info.RedirectStandardOutput = true;
        var process = Process.Start(info)!;
        try
        {
            job.Add(process);
            // Never forward the proxy configuration or request details to console logs.
            _ = process.StandardError.BaseStream.CopyToAsync(Stream.Null);
            _ = process.StandardOutput.BaseStream.CopyToAsync(Stream.Null);
            return process;
        }
        catch { StopChild(process); throw; }
    }

    private static byte[] Config()
    {
        var encrypted = File.ReadAllBytes(Path.Combine(Root, "client.dpapi"));
        var password = ProtectedData.Unprotect(encrypted, null, DataProtectionScope.CurrentUser);
        try
        {
            return JsonSerializer.SerializeToUtf8Bytes(new {
                log = new { disabled = true },
                inbounds = new[] { new { type = "http", listen = "127.0.0.1", listen_port = AppPort } },
                outbounds = new object[] {
                    new { type = "http", tag = "sg", server = "127.0.0.1", server_port = ForwardPort,
                        username = "splitflow", password = System.Text.Encoding.UTF8.GetString(password) },
                    new { type = "direct", tag = "native" }
                },
                route = new { rules = new object[] {
                    new { domain_suffix = Domains, action = "route", outbound = "sg" }
                }, final = "native" }
            });
        }
        finally { CryptographicOperations.ZeroMemory(password); }
    }

    internal async Task Connect(CancellationToken token)
    {
        if (Started) throw new InvalidOperationException();
        try
        {
            Step = "配置与程序校验";
            var cfg = JsonSerializer.Deserialize<Settings>(File.ReadAllBytes(Path.Combine(Root, "settings.json")))!;
            var plink = Path.Combine(Sg, "plink.exe");
            var sing = Path.Combine(Root, "sing-box.exe");
            CheckHash(plink, cfg.PlinkHash);
            CheckHash(sing, cfg.SingBoxHash);
            using var profile = Registry.CurrentUser.OpenSubKey(@"Software\SimonTatham\PuTTY\Sessions\" + cfg.Profile);
            if (profile == null || !cfg.Host.Equals(profile.GetValue("HostName")) || cfg.Pins.Length == 0 ||
                !"ssh".Equals(profile.GetValue("Protocol")) || !22.Equals(profile.GetValue("PortNumber")) ||
                Convert.ToInt32(profile.GetValue("LocalPortAcceptAll", 0)) != 0 ||
                !string.IsNullOrEmpty(profile.GetValue("PortForwardings") as string) ||
                !string.IsNullOrEmpty(profile.GetValue("RemoteCommand") as string)) throw new InvalidOperationException();
            Step = "本地端口占用";
            CheckPort(ForwardPort); CheckPort(AppPort);
            Step = "请先登录 Kerberos";
            if (!SignedIn()) throw new InvalidOperationException();
            Step = "Devbox SSH 连接";
            var sshInfo = Kerberos("klist.exe");
            sshInfo.FileName = plink;
            foreach (var arg in new[] { "-load", cfg.Profile, "-batch", "-N", "-T", "-noagent", "-a", "-x", "-noshare" })
                sshInfo.ArgumentList.Add(arg);
            foreach (var pin in cfg.Pins) { sshInfo.ArgumentList.Add("-hostkey"); sshInfo.ArgumentList.Add(pin); }
            sshInfo.ArgumentList.Add("-L");
            sshInfo.ArgumentList.Add($"127.0.0.1:{ForwardPort}:127.0.0.1:17890");
            ssh = StartChild(sshInfo);
            await WaitForListener(ssh, ForwardPort, token);
            Step = "启动本地分流";
            var payload = Config();
            try
            {
                gateway = StartChild(new ProcessStartInfo(sing, "run -c stdin"));
                await gateway.StandardInput.BaseStream.WriteAsync(payload, token);
                gateway.StandardInput.Close();
            }
            finally { CryptographicOperations.ZeroMemory(payload); }
            await WaitForListener(gateway, AppPort, token);
            await Verify(token);
        }
        catch { Disconnect(); throw; }
    }

    internal async Task Verify(CancellationToken token)
    {
        Step = "连接已断开";
        if (!Alive || !ChildJob.OwnsLoopback(ssh!.Id, ForwardPort) || !ChildJob.OwnsLoopback(gateway!.Id, AppPort))
            throw new InvalidOperationException();
        using var client = new HttpClient(new HttpClientHandler { Proxy = new WebProxy(Proxy), UseProxy = true, AllowAutoRedirect = false, UseCookies = false }) { Timeout = TimeSpan.FromSeconds(12) };
        Step = "Google 登录服务";
        using var login = JsonDocument.Parse(await client.GetByteArrayAsync("https://accounts.google.com/.well-known/openid-configuration", token));
        if (login.RootElement.GetProperty("issuer").GetString() != "https://accounts.google.com") throw new InvalidDataException();
        Step = "Gemini 公开接口";
        using var api = JsonDocument.Parse(await client.GetByteArrayAsync("https://generativelanguage.googleapis.com/$discovery/rest?version=v1beta", token));
        if (api.RootElement.GetProperty("name").GetString() != "generativelanguage" || !Alive) throw new InvalidDataException();
        Step = "网络就绪 · 模型未验收";
    }

    private static void StopChild(Process? p)
    {
        if (p == null) return;
        try { if (!p.HasExited) { p.Kill(); p.WaitForExit(3000); } }
        catch (InvalidOperationException) { }
        finally { p.Dispose(); }
    }
    internal void Disconnect()
    {
        StopChild(gateway); gateway = null;
        StopChild(ssh); ssh = null;
    }
    public void Dispose() { try { Disconnect(); } finally { job.Dispose(); } }
}
