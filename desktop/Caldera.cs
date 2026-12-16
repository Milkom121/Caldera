using System;
using System.IO;
using System.Drawing;
using System.Diagnostics;
using System.Windows.Forms;
using System.Threading;
using System.Threading.Tasks;
using System.Runtime.InteropServices;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
[assembly: System.Reflection.AssemblyTitle("Caldera")]
[assembly: System.Reflection.AssemblyProduct("Caldera")]
[assembly: System.Reflection.AssemblyDescription("Finestra desktop per Caldera")]
[assembly: System.Reflection.AssemblyVersion("1.0.0.0")]

internal sealed class Caldera : Form {
    const string Origin = "http://127.0.0.1:8088";
    static readonly string Root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "Basalt");
    static readonly string Data = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Basalt\WebView2");
    static CoreWebView2Environment env;
    static EventWaitHandle activate;
    static Caldera panel;
    readonly bool main;
    readonly WebView2 view = new WebView2();
    readonly Label message = new Label();
    readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
    bool starting;
    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int value, int size);
    [STAThread] static void Main() {
        bool first;
        using (activate = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\Caldera.Desktop.Show.8088", out first)) {
            if (!first) { activate.Set(); return; }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new Caldera(true, Origin + "/italiano"));
        }
    }

    Caldera(bool chat, string url) {
        main = chat;
        Text = chat ? "Caldera" : "Caldera · Pannello motore";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.FromArgb(26,25,33);
        Rectangle area = Screen.FromPoint(Cursor.Position).WorkingArea;
        double scale;
        using (Graphics g = CreateGraphics()) scale = g.DpiX / 96.0;
        Size = new Size(Math.Min(area.Width, (int)(1240 * scale)), Math.Min(area.Height, (int)(850 * scale)));
        MinimumSize = new Size(480,380);
        int dark = 1;
        DwmSetWindowAttribute(Handle,20,ref dark,4);
        message.Dock = DockStyle.Fill;
        message.TextAlign = ContentAlignment.MiddleCenter;
        message.Font = new Font("Segoe UI", 13);
        message.ForeColor = Color.WhiteSmoke;
        message.Text = "Avvio di Caldera…";
        view.Dock = DockStyle.Fill;
        view.DefaultBackgroundColor = BackColor;
        view.AllowExternalDrop = false;
        Controls.Add(view);
        Controls.Add(message);
        message.BringToFront();
        Shown += async delegate {
            if (main) {
                timer.Interval = 300;
                timer.Tick += async delegate {
                    if (!activate.WaitOne(0)) return;
                    RestoreWindow();
                    if (starting || view.CoreWebView2 == null) return;
                    try {
                        string state = await view.ExecuteScriptAsync("document.getElementById('state')?.textContent");
                        if (state == "\"Spento\"" || state == "\"Disconnesso\"") await StartView(url);
                    } catch (Exception) { }
                };
                timer.Start();
            }
            await StartView(url);
        };
        FormClosed += delegate { timer.Dispose(); if (main && panel != null && !panel.IsDisposed) panel.Close(); };
    }
    void RestoreWindow() {
        if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
        Activate();
        view.Focus();
    }
    static void LaunchEngine() {
        var info = new ProcessStartInfo(Path.Combine(Root,@".venv\Scripts\pythonw.exe"),
            "-X utf8 \"" + Path.Combine(Root,"basalt_it.py") + "\" --senza-browser");
        info.WorkingDirectory = Root;
        info.UseShellExecute = false;
        info.CreateNoWindow = true;
        using (Process p = Process.Start(info)) {
            p.WaitForExit();
            if (p.ExitCode != 0) throw new InvalidOperationException("Avvio del motore non riuscito. Consulta avvio.log nella cartella del motore Basalt.");
        }
    }
    static bool IsLocal(string url) {
        Uri u;
        return Uri.TryCreate(url,UriKind.Absolute,out u) && u.GetLeftPart(UriPartial.Authority)==Origin;
    }
    static void OpenLink(string url, bool clicked) {
        if (IsLocal(url)) {
            if (panel == null || panel.IsDisposed) {
                panel = new Caldera(false, url);
                panel.Show();
            } else {
                if (panel.view.CoreWebView2 != null && panel.view.Source.AbsoluteUri != url) panel.view.CoreWebView2.Navigate(url);
                panel.RestoreWindow();
            }
            return;
        }
        Uri u;
        if (clicked && Uri.TryCreate(url,UriKind.Absolute,out u) && (u.Scheme=="http" || u.Scheme=="https")) {
            try { Process.Start(new ProcessStartInfo(u.AbsoluteUri) { UseShellExecute=true }); }
            catch (Exception e) { MessageBox.Show(e.Message,"Caldera"); }
        }
    }
    async Task StartView(string url) {
        starting = true;
        message.Visible = true;
        try {
            if (main) await Task.Run((Action)LaunchEngine);
            if (IsDisposed) return;
            if (env == null) env = await CoreWebView2Environment.CreateAsync(null,Data,null);
            if (IsDisposed) return;
            if (view.CoreWebView2 == null) {
                await view.EnsureCoreWebView2Async(env);
                if (IsDisposed) return;
                var core = view.CoreWebView2;
                core.Settings.IsStatusBarEnabled = false;
                core.Settings.AreDevToolsEnabled = false;
                core.Settings.IsWebMessageEnabled = false;
                core.Settings.AreHostObjectsAllowed = false;
                core.Settings.IsPasswordAutosaveEnabled = false;
                core.Settings.IsGeneralAutofillEnabled = false;
                core.Settings.AreBrowserAcceleratorKeysEnabled = false;
                core.NewWindowRequested += (s,e) => { e.Handled = true; OpenLink(e.Uri,e.IsUserInitiated); };
                core.NavigationStarting += (s,e) => {
                    if (!IsLocal(e.Uri)) { e.Cancel = true; if (e.IsUserInitiated) OpenLink(e.Uri,true); }
                };
                core.NavigationCompleted += OnReady;
                if (main) await core.AddScriptToExecuteOnDocumentCreatedAsync(@"
                    if(location.pathname==='/italiano'){
                      const ask=window.confirm.bind(window);
                      window.confirm = text => ask(String(text).replace('in questo browser','in Caldera').replace('dal browser','da Caldera'));
                      addEventListener('DOMContentLoaded',()=>{
                        const foot=document.querySelector('.foot');
                        if(foot) foot.textContent='Chat e allegati salvati su questo PC · Maiusc + Invio per andare a capo';
                        const note=document.getElementById('note');
                        if(note) new MutationObserver(()=>{
                          const old=note.textContent;
                          const text=old.replace('la scheda','la finestra').replace('dal desktop','da Start o con l’icona sul desktop').replace('spazio del browser','spazio su disco').replace('in questo browser','in questa finestra').replace('Questo browser non permette di salvare la cronologia.','Impossibile salvare la cronologia in Caldera.');
                          if(text!==old) note.textContent=text;
                        }).observe(note,{childList:true});
                      });
                    }");
            }
            if (!IsDisposed) view.CoreWebView2.Navigate(url);
        } catch (Exception ex) { Fail(ex.Message); }
        finally { starting = false; }
    }
    void Fail(string detail) {
        if (IsDisposed) return;
#if CHECK
        File.WriteAllText(Path.Combine(RootTest,"check.txt"),"ERROR " + detail);
#else
        MessageBox.Show(this,detail,"Caldera",MessageBoxButtons.OK,MessageBoxIcon.Error);
#endif
        Close();
    }
#if CHECK
    static readonly string RootTest = Environment.GetEnvironmentVariable("BASALT_CHECK");
#endif
    void OnReady(object sender, CoreWebView2NavigationCompletedEventArgs e) {
        if (IsDisposed || e.WebErrorStatus == CoreWebView2WebErrorStatus.OperationCanceled) return;
        if (!e.IsSuccess) { Fail("Impossibile aprire l'interfaccia locale di Caldera. " + e.WebErrorStatus); return; }
        message.Visible = false;
        view.Focus();
#if CHECK
        Check();
#endif
    }
#if CHECK
    async void Check() {
        try {
            await Task.Delay(1500);
            if (!main) {
                File.WriteAllText(Path.Combine(RootTest,"panel.txt"),await view.ExecuteScriptAsync("({title:document.title,local:location.origin,body:!!document.body})"));
                return;
            }
            string status = await view.ExecuteScriptAsync(@"({models:document.getElementById('model').options.length,chatCount:document.querySelectorAll('#history .entry').length,historyLoaded:!!document.querySelector('#history > *'),input:!!document.getElementById('prompt'),foot:document.querySelector('.foot').textContent,db:!!db})");
            File.WriteAllText(Path.Combine(RootTest,"check.txt"),status);
            await view.ExecuteScriptAsync("document.querySelector('a[href=\"/\"]').click()");
            await Task.Delay(4200);
            Close();
        } catch (Exception ex) { Fail(ex.Message); }
    }
#endif
}
