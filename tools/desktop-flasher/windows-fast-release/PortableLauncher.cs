using System;
using System.IO;
using System.Reflection;
using System.Text;
using System.Windows.Forms;
using System.Diagnostics;

[assembly: AssemblyTitle("MeshCore OTA")]
[assembly: AssemblyProduct("MeshCore OTA")]
[assembly: AssemblyVersion("1.5.0.0")]
[assembly: AssemblyFileVersion("1.5.0.0")]
[assembly: AssemblyInformationalVersion("1.5.0")]

internal static partial class MeshCoreLauncher
{
    static readonly Stopwatch Clock = Stopwatch.StartNew();

    [STAThread]
    static int Main(string[] args)
    {
        bool verify = Array.IndexOf(args, "--verify-package") >= 0;
        bool smoke = Array.IndexOf(args, "--smoke-test") >= 0;
        bool measure = Array.IndexOf(args, "--startup-check") >= 0;
        bool prepareOnly = Array.IndexOf(args, "--prepare-cache") >= 0;
        string log = null;
        try {
            var dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ota-app");
            if (Path.IsPathRooted(dir)) { Directory.CreateDirectory(dir); log = Path.Combine(dir, "startup.log"); }
        } catch { }
        try {
            WriteLog(log, "launcher " + Environment.Version + " " + Environment.OSVersion.Version);
            if (verify) {
                VerifyEmbeddedBundle();
                WriteLog(log, "package-ok");
                return 0;
            }
            string root = FindCache();
            if (root == null) {
                WriteLog(log, "cache-miss");
                root = smoke || measure || prepareOnly ? PrepareCache() : PrepareWithFeedback();
                WriteLog(log, "cache-ready");
            } else {
                WriteLog(log, "cache-hit");
            }
            if (!prepareOnly)
                using (var stream = typeof(MeshCoreLauncher).Assembly.GetManifestResourceStream("MeshCore.ps1"))
                using (var reader = new StreamReader(stream, Encoding.UTF8, true)) {
                    string script = reader.ReadToEnd();
                    if (script.Length < 1000) throw new InvalidDataException("Скрипт интерфейса повреждён.");
                    Run(root, script, smoke, measure, log);
                }
            return 0;
        } catch (Exception error) {
            var detail = error.InnerException ?? error;
            WriteLog(log, "ERROR " + detail);
            if (!verify && !smoke && !measure && !prepareOnly)
                MessageBox.Show("Не удалось запустить MeshCore.\n\n" + detail.Message +
                    (log == null ? "" : "\n\nЖурнал: " + log), "MeshCore OTA", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }

    static void Run(string root, string script, bool smoke, bool measure, string log) {
        // Load the installed Windows PowerShell only after diagnostics start.
        // No python launch, profile script or global policy change here.
        var automation = Assembly.Load("System.Management.Automation, Version=3.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35");
        var session = automation.GetType("System.Management.Automation.Runspaces.InitialSessionState", true);
        var factory = automation.GetType("System.Management.Automation.Runspaces.RunspaceFactory", true);
        var spaceType = automation.GetType("System.Management.Automation.Runspaces.Runspace", true);
        var powershell = automation.GetType("System.Management.Automation.PowerShell", true);
        var settings = session.GetMethod("CreateDefault", Type.EmptyTypes).Invoke(null, null);
        using (var runspace = (IDisposable)factory.GetMethod("CreateRunspace", new [] {session}).Invoke(null, new [] {settings})) {
            spaceType.GetProperty("ApartmentState").SetValue(runspace, System.Threading.ApartmentState.STA, null);
            var thread = spaceType.GetProperty("ThreadOptions");
            thread.SetValue(runspace, Enum.Parse(thread.PropertyType, "UseCurrentThread"), null);
            spaceType.GetMethod("Open", Type.EmptyTypes).Invoke(runspace, null);
            WriteLog(log, "powershell-ready");
            spaceType.GetProperty("DefaultRunspace").SetValue(null, runspace, null);
            try {
                object proxy = spaceType.GetProperty("SessionStateProxy").GetValue(runspace, null);
                var set = proxy.GetType().GetMethod("SetVariable", new [] { typeof(string), typeof(object) });
                set.Invoke(proxy, new object[] { "MeshCorePortableDirectory", root });
                set.Invoke(proxy, new object[] { "MeshCorePortableSmoke", smoke });
                set.Invoke(proxy, new object[] { "MeshCorePortableMeasure", measure });
                set.Invoke(proxy, new object[] { "MeshCorePortableMark", new Action<string>(s => WriteLog(log, s)) });
                using (var shell = (IDisposable)powershell.GetMethod("Create", Type.EmptyTypes).Invoke(null, null)) {
                    powershell.GetProperty("Runspace").SetValue(shell, runspace, null);
                    powershell.GetMethod("AddScript", new [] {typeof(string), typeof(bool)}).Invoke(shell, new object[] {script, false});
                    bool invoked = false;
                    foreach (var method in powershell.GetMethods())
                        if (method.Name == "Invoke" && !method.IsGenericMethod && method.GetParameters().Length == 0) {
                            method.Invoke(shell, null);
                            invoked = true;
                            break;
                        }
                    if (!invoked) throw new MissingMethodException("Windows PowerShell Invoke()");
                    if ((bool)powershell.GetProperty("HadErrors").GetValue(shell, null)) {
                        var streams = powershell.GetProperty("Streams").GetValue(shell, null);
                        var errors = (System.Collections.IEnumerable)streams.GetType().GetProperty("Error").GetValue(streams, null);
                        foreach (var entry in errors) throw new InvalidOperationException(entry.ToString());
                        throw new InvalidOperationException("Ошибка интерфейса PowerShell.");
                    }
                }
            } finally { spaceType.GetProperty("DefaultRunspace").SetValue(null, null, null); }
        }
        WriteLog(log, smoke ? "smoke-ok" : "closed");
    }

    static void WriteLog(string log, string text) {
        if (log == null) return;
        try { File.AppendAllText(log, DateTime.UtcNow.ToString("o") + " [" + Clock.ElapsedMilliseconds + " ms] " + text + Environment.NewLine, Encoding.UTF8); }
        catch { }
    }
}
