// Window lifetime belongs to WinForms even when the renderer is frozen.
using System;
using System.Drawing;
using System.IO;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

sealed class BackupWindow : Form {
    readonly WebView2 view = new WebView2();
    readonly string url;
    readonly bool test;
    readonly bool hidden;
    int result = 0;
    bool closing;
    int reloads;

    [System.Runtime.InteropServices.DllImport("user32.dll")]
    static extern bool SetProcessDPIAware();

    static void Send(string text) {
        Console.Out.WriteLine(text);
        Console.Out.Flush();
    }

    BackupWindow(string address, bool check, bool hide) {
        url = address;
        test = check;
        hidden = check || hide;
        Text = "Backup · 相册备份助手";
        Icon = new Icon(typeof(BackupWindow), "Backup.ico");
        StartPosition = FormStartPosition.CenterScreen;
        MinimumSize = new Size(640,480);
        var area = Screen.PrimaryScreen.WorkingArea;
        Size = new Size(Math.Min(area.Width,1280),Math.Min(area.Height,880));
        if (hidden) { Opacity = 0; ShowInTaskbar = false; }
        view.Dock = DockStyle.Fill;
        Controls.Add(view);
        Shown += Initialize;
        FormClosing += delegate { closing = true; };
    }

    void Fail() {
        if (!closing) { result = 3; Close(); }
    }

    async void Initialize(object sender, EventArgs args) {
        try {
            var input = new Thread(ReadCommands) { IsBackground = true };
            input.Start();
            string storage = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                          "China-Pony","Backup",hidden ? "WebViewTest" : "WebView");
            var env = await CoreWebView2Environment.CreateAsync(null,storage,null);
            if (closing) return;
            await view.EnsureCoreWebView2Async(env);
            if (closing) return;
            var core = view.CoreWebView2;
            core.Settings.AreDevToolsEnabled = false;
            core.Settings.AreHostObjectsAllowed = false;
            core.Settings.IsWebMessageEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.NewWindowRequested += delegate(object o,CoreWebView2NewWindowRequestedEventArgs e) {
                e.Handled = true;
                if (!e.IsUserInitiated || hidden) return;
                if (e.Uri == "https://developer.android.com/studio/terms") Send("terms");
                if (e.Uri == "https://developer.android.com/tools/releases/platform-tools") Send("tools");
            };
            core.NavigationStarting += delegate(object o,CoreWebView2NavigationStartingEventArgs e) {
                var home = new Uri(url).GetLeftPart(UriPartial.Path);
                if (e.Uri != url && e.Uri != home && e.Uri != home+"#page") e.Cancel = true;
            };
            core.NavigationCompleted += delegate(object o,CoreWebView2NavigationCompletedEventArgs e) {
                if (!e.IsSuccess) { Fail(); return; }
                result = 0;
                Send("ready");
                if (test) BeginInvoke(new Action(Close));
            };
            core.ProcessFailed += delegate(object o,CoreWebView2ProcessFailedEventArgs e) {
                if (closing) return;
                if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited) Fail();
                else if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited) {
                    if (++reloads > 2) { Fail(); return; }
                    Send("renderer-restart");
                    try { core.Reload(); } catch { Fail(); }
                }
            };
            core.Navigate(url);
        } catch { Fail(); }
    }

    void ReadCommands() {
        try {
            while (true) {
                var cmd = Console.ReadLine();
                if (cmd == null || cmd == "quit") {
                    BeginInvoke(new Action(Close));
                    return;
                }
                if (cmd == "show") BeginInvoke(new Action(delegate {
                    if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
                    Show();
                    Activate();
                }));
            }
        } catch (InvalidOperationException) { }
    }

    [STAThread]
    static int Main(string[] args) {
        try {
            var address = Console.ReadLine();
            if (!System.Text.RegularExpressions.Regex.IsMatch(address,@"^http://127\.0\.0\.1:\d{1,5}/#[0-9a-f]{64}$"))
                return 2;
            SetProcessDPIAware();
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            using (var window = new BackupWindow(address,args.Length == 1 && args[0] == "--check",args.Length == 1 && args[0] == "--hidden")) {
                Application.Run(window);
                return window.result;
            }
        } catch { return 2; }
    }
}
