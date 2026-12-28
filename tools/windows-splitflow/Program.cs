using System.Diagnostics;
using System.Net.NetworkInformation;
using Microsoft.Win32;

namespace SplitFlow;

internal static class Program
{
    internal const string ReadyName = @"Local\SplitFlow.GoogleAI.Ready";
    internal const string ActivateName = @"Local\SplitFlow.GoogleAI.Activate";
    internal const string RequestName = @"Local\SplitFlow.GoogleAI.Connect";
    internal const string FailedName = @"Local\SplitFlow.GoogleAI.Failed";
    internal const string Desktop = @"Programs\antigravity\Antigravity.exe";
    internal static readonly string LogPath = Path.Combine(Connection.Root, "status.log");

    // A command-line caller must exit even when it has just started the long-lived tray.
    private static bool EnsureReady()
    {
        using var ready = new EventWaitHandle(false, EventResetMode.ManualReset, ReadyName);
        if (ready.WaitOne(0)) return true;
        using var failed = new EventWaitHandle(false, EventResetMode.ManualReset, FailedName);
        using var request = new EventWaitHandle(false, EventResetMode.AutoReset, RequestName);
        failed.Reset();
        if (!Mutex.TryOpenExisting(@"Local\SplitFlow.GoogleAI.Tray", out var existing))
        {
            Process.Start(new ProcessStartInfo(Application.ExecutablePath, "--tray") { UseShellExecute = true })?.Dispose();
        }
        existing?.Dispose();
        request.Set();
        return WaitHandle.WaitAny([ready, failed], TimeSpan.FromMinutes(3)) == 0;
    }
    internal static void Status(string text)
    {
        try { File.AppendAllText(LogPath, $"{DateTimeOffset.Now:O} {text}\n"); }
        catch (IOException) { }
    }

    [STAThread]
    static int Main(string[] args)
    {
        ApplicationConfiguration.Initialize();
        if (args is ["--ready"])
        {
            return EventWaitHandle.TryOpenExisting(ReadyName, out var e) && e.WaitOne(0) ? 0 : 1;
        }
        if (args is ["--ensure"] or ["--desktop"])
        {
            bool desktop = args[0] == "--desktop";
            if (!EnsureReady())
            {
                if (desktop) MessageBox.Show("新加坡连接未就绪。请检查 SplitFlow 托盘中的登录及网络状态。未使用旧代理。", "SplitFlow");
                return 1;
            }
            if (desktop) Tray.Launch(Desktop, false);
            return 0;
        }
        using var single = new Mutex(true, @"Local\SplitFlow.GoogleAI.Tray", out bool owner);
        if (!owner)
        {
            if (args is ["--test"]) return 2;
            if (args is ["--tray"] or ["--startup"]) return 0;
            if (!EventWaitHandle.TryOpenExisting(ActivateName, out var signal)) return 2;
            using (signal) signal.Set();
            return 0;
        }
        if (args is ["--test"]) return Test().GetAwaiter().GetResult();
        using var tray = new Tray(args is ["--connect"] or ["--startup"], args is ["--startup"]);
        Application.Run(tray);
        return 0;
    }

    static async Task<int> Test()
    {
        using var connection = new Connection();
        try
        {
            await connection.Connect(CancellationToken.None);
            Status("TEST: " + connection.Step);
            connection.Disconnect();
            Status("TEST: stopped");
            return 0;
        }
        catch (Exception ex) { Status($"TEST: {connection.Step}: {ex.GetType().Name}"); return 1; }
    }
}

internal sealed class Tray : ApplicationContext
{
    private readonly Connection connection = new();
    private readonly EventWaitHandle ready = new(false, EventResetMode.ManualReset, Program.ReadyName);
    private readonly EventWaitHandle activate = new(false, EventResetMode.AutoReset, Program.ActivateName);
    private readonly EventWaitHandle request = new(false, EventResetMode.AutoReset, Program.RequestName);
    private readonly EventWaitHandle failed = new(false, EventResetMode.ManualReset, Program.FailedName);
    private readonly NotifyIcon icon = new() { Icon = SystemIcons.Application, Text = "SplitFlow · 未连接" };
    private readonly ContextMenuStrip menu = new();
    private readonly ToolStripMenuItem state = new("未连接") { Enabled = false };
    private readonly ToolStripMenuItem toggle = new("连接新加坡");
    private readonly ToolStripMenuItem verify = new("重新检测网络");
    private readonly ToolStripMenuItem launch = new("启动应用");
    private readonly ToolStripMenuItem startup = new("登录 Windows 时启动托盘");
    private readonly System.Windows.Forms.Timer timer = new() { Interval = 2000 };
    private CancellationTokenSource? active;
    private volatile bool recheck;
    private bool quitting;
    private DateTime lastCheck;
    private DateTime nextRenewal;
    private bool renewing;
    private const string RunPath = @"Software\Microsoft\Windows\CurrentVersion\Run";
    private const string RunName = "SplitFlow.GoogleAI";
    private static string RunValue => $"\"{Application.ExecutablePath}\" --startup";
    private DateTime retryAt = DateTime.MaxValue;
    private int retries;
    private bool interactive;
    private Process? login;

    internal Tray(bool connect, bool background)
    {
        menu.Items.AddRange(new ToolStripItem[] { state, new ToolStripSeparator(), toggle, verify, launch });
        menu.Items.Add("登录 Kerberos…", null, (_, _) =>
        {
            if (active != null || renewing) return;
            if (!connection.Started) Check(true, forceLogin: true);
            else Login(); // Refresh without interrupting a healthy tunnel.
        });
        menu.Items.Add(startup);
        menu.Items.Add("查看状态记录", null, (_, _) => Process.Start(new ProcessStartInfo("notepad.exe") { ArgumentList = { Program.LogPath } }));
        menu.Items.Add("退出", null, (_, _) => Stop(true));
        launch.DropDownItems.Add("Antigravity Desktop", null, (_, _) => Launch(@"Programs\antigravity\Antigravity.exe", false));
        launch.DropDownItems.Add("Antigravity IDE", null, (_, _) => Launch(@"Programs\Antigravity IDE\Antigravity IDE.exe", false));
        launch.DropDownItems.Add("Gemini Web（独立配置）", null, (_, _) => Launch(@"Google\Chrome\Application\chrome.exe", true));
        toggle.Click += (_, _) => { if (connection.Started || active != null) Stop(false); else Check(true); };
        verify.Click += (_, _) => Check(false);
        startup.Checked = Registry.GetValue(@"HKEY_CURRENT_USER\" + RunPath, RunName, null) as string == RunValue;
        startup.Click += (_, _) => ToggleStartup();
        icon.ContextMenuStrip = menu;
        icon.MouseClick += (_, e) => { if (e.Button == MouseButtons.Left) menu.Show(Cursor.Position); };
        icon.Visible = true;
        SetState("未连接", false);
        NetworkChange.NetworkAddressChanged += NetworkChanged;
        SystemEvents.PowerModeChanged += PowerChanged;
        timer.Tick += (_, _) =>
        {
            bool showMenu = activate.WaitOne(0);
            bool requested = request.WaitOne(0) || showMenu;
            if (showMenu) menu.Show(Cursor.Position);
            if (requested || connect || DateTime.UtcNow >= retryAt)
            {
                bool prompt = requested || (connect && !background);
                connect = false;
                retryAt = DateTime.MaxValue;
                if (requested) retries = 0;
                if (!connection.Started && active == null) Check(true, prompt);
                else if (requested) interactive = true;
            }
            if (active != null || !connection.Started) return;
            if (!connection.Alive) { Fault("连接已断开"); return; }
            if (recheck || DateTime.UtcNow - lastCheck > TimeSpan.FromMinutes(10)) Check(false);
            else if (!renewing && DateTime.UtcNow >= nextRenewal && login is not { HasExited: false }) Renew();
        };
        timer.Start();
    }

    private async void Renew()
    {
        renewing = true;
        try
        {
            if (!Connection.SignedIn())
            {
                nextRenewal = DateTime.UtcNow.AddHours(1);
                Program.Status("Kerberos 已过期 · 现有连接保留，重连时需登录");
                return;
            }
            bool ok = await Connection.RenewTicket();
            nextRenewal = DateTime.UtcNow.AddHours(ok ? 8 : 1);
            Program.Status(ok ? "Kerberos 续期成功" : "Kerberos 未续期 · 保留现有连接");
        }
        catch (Exception ex)
        {
            nextRenewal = DateTime.UtcNow.AddHours(1);
            Program.Status("Kerberos 续期失败 · " + ex.GetType().Name);
        }
        finally { renewing = false; }
    }

    private void SetState(string message, bool online)
    {
        if (online) ready.Set(); else ready.Reset();
        state.Text = message;
        icon.Text = "SplitFlow · " + message;
        icon.Icon = online ? SystemIcons.Information : SystemIcons.Application;
        toggle.Text = active != null ? "取消检测并断开" : connection.Started ? "断开连接" : "连接新加坡";
        launch.Enabled = verify.Enabled = online;
        Program.Status(message);
    }
    private void NetworkChanged(object? sender, EventArgs e) => recheck = true;
    private void PowerChanged(object sender, PowerModeChangedEventArgs e) { if (e.Mode == PowerModes.Resume) recheck = true; }

    private async void Check(bool start, bool prompt = true, bool forceLogin = false)
    {
        if (active != null) return;
        interactive = start && prompt;
        retryAt = DateTime.MaxValue;
        recheck = false;
        using var cts = new CancellationTokenSource();
        active = cts;
        SetState(start ? "正在连接" : "正在复检", !start && connection.Alive);
        verify.Enabled = false;
        bool authenticating = start;
        try
        {
            if (start && (forceLogin || !await Task.Run(Connection.SignedIn, cts.Token)))
            {
                cts.Token.ThrowIfCancellationRequested();
                if (!interactive)
                {
                    active = null;
                    Fault("请先登录 Kerberos", false);
                    return;
                }
                SetState("等待 Kerberos 登录", false);
                var process = Login();
                await process.WaitForExitAsync(cts.Token);
                if (process.ExitCode != 0 || !Connection.SignedIn()) throw new InvalidOperationException();
            }
            cts.Token.ThrowIfCancellationRequested();
            authenticating = false;
            if (start) await connection.Connect(cts.Token); else await connection.Verify(cts.Token);
            cts.Token.ThrowIfCancellationRequested();
            retries = 0;
            lastCheck = DateTime.UtcNow;
            active = null;
            SetState(connection.Step, true);
        }
        catch (Exception ex)
        {
            active = null;
            if (cts.IsCancellationRequested) StopNow();
            else if (authenticating) Fault("Kerberos 登录未完成", false);
            else { Program.Status(ex.GetType().Name); Fault(connection.Step); }
        }
    }
    private void Fault(string step, bool retry = true)
    {
        connection.Disconnect();
        SetState("未连接 · " + step, false);
        failed.Set();
        if (retry && retries < 3 && (step is "连接已断开" or "Devbox SSH 连接" or "Google 登录服务" or "Gemini 公开接口"))
        {
            retryAt = DateTime.UtcNow.AddSeconds(15 * (1 << retries++));
            if (retries > 1) return;
        }
        icon.ShowBalloonTip(5000, "SplitFlow", step + (retryAt != DateTime.MaxValue ? "。将自动重连。" : "。请从托盘或反重力入口重连。"), ToolTipIcon.Warning);
    }
    private void Stop(bool quit)
    {
        if (connection.Started && MessageBox.Show("已启动的应用可能需要重启。请先保存任务，确定要断开吗？", "SplitFlow", MessageBoxButtons.OKCancel) != DialogResult.OK) return;
        quitting = quit;
        if (active != null) active.Cancel(); else StopNow();
    }
    private void StopNow()
    {
        retryAt = DateTime.MaxValue;
        retries = 0;
        ready.Reset(); failed.Set(); connection.Disconnect(); SetState("未连接", false);
        if (quitting) ExitThread();
    }
    private Process Login()
    {
        if (login is { HasExited: false }) return login;
        login?.Dispose();
        var path = Path.Combine(Connection.Root, "Login.ps1");
        return login = Process.Start(new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe")) {
            UseShellExecute = true, ArgumentList = { "-NoLogo", "-NoProfile", "-File", path }
        })!;
    }
    private void ToggleStartup()
    {
        using var key = Registry.CurrentUser.CreateSubKey(RunPath);
        if (key.GetValue(RunName) is string old && old != RunValue) { MessageBox.Show("已存在其他启动项，未覆盖。"); return; }
        if (startup.Checked) key.DeleteValue(RunName, false); else key.SetValue(RunName, RunValue);
        startup.Checked = !startup.Checked;
    }
    internal static void Launch(string relative, bool browser)
    {
        if (!EventWaitHandle.TryOpenExisting(Program.ReadyName, out var gate)) return;
        using (gate) if (!gate.WaitOne(0)) return;
        var path = Path.Combine(browser ? Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles) : Connection.Local, relative);
        if (!File.Exists(path)) { MessageBox.Show("未找到应用：" + path); return; }
        if (!browser && Process.GetProcessesByName(Path.GetFileNameWithoutExtension(path)).Length > 0)
        {
            MessageBox.Show("应用已在运行。请保存工作并完全退出，再从 SplitFlow 打开，以免复用旧连接。", "SplitFlow"); return;
        }
        var info = new ProcessStartInfo(path) { UseShellExecute = false, WorkingDirectory = Path.GetDirectoryName(path)! };
        info.ArgumentList.Add("--proxy-server=" + Connection.Proxy);
        info.ArgumentList.Add("--proxy-bypass-list=<local>;*.byted.org;*.bytedance.net;*.bytedance.com;10.0.0.0/8;172.16.0.0/12;192.168.0.0/16");
        if (browser)
        {
            info.ArgumentList.Add("--user-data-dir=" + Path.Combine(Connection.Root, "GeminiProfile"));
            info.ArgumentList.Add("--no-first-run");
            info.ArgumentList.Add("https://gemini.google.com/");
        }
        else
        {
            info.Environment["HTTP_PROXY"] = info.Environment["HTTPS_PROXY"] = Connection.Proxy;
            info.Environment["NO_PROXY"] = "localhost,127.0.0.1,::1,.byted.org,.bytedance.net,.bytedance.com";
        }
        Process.Start(info)?.Dispose();
    }
    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            NetworkChange.NetworkAddressChanged -= NetworkChanged;
            SystemEvents.PowerModeChanged -= PowerChanged;
            timer.Dispose(); icon.Visible = false; icon.Dispose(); menu.Dispose();
            ready.Reset(); failed.Set(); failed.Dispose(); request.Dispose(); login?.Dispose();
            ready.Dispose(); activate.Dispose(); connection.Dispose();
        }
        base.Dispose(disposing);
    }
}
