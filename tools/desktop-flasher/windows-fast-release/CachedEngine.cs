using System;
using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

internal static partial class MeshCoreLauncher
{
    static readonly string[] Required = {
        "ommesh.ico", "ommesh.png", "engine/python.exe", "engine/python311.dll",
        "engine/python311.zip", "engine/ota_app.py", "engine/nrf_flash.py", "engine/usb_text_console.py", "engine/usb_flash.py",
        "engine/usb_flash.py", "engine/firmware_catalog.py", "engine/firmware_library.py",
        "engine/desktop_connections.py", "engine/wifi_discovery.py", "engine/serial/__init__.py"
    };

    static string CacheParent() {
        var local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if (!Path.IsPathRooted(local))
            throw new IOException("Windows не предоставила локальную папку приложения.");
        return Path.Combine(local, "ota-app", "engine-cache");
    }

    static string CachePath() { return Path.Combine(CacheParent(), "v1-" + BundleIdentity.Sha256.Substring(0, 24)); }

    static bool IsReparse(string path) {
        return (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0;
    }

    static void CheckNotReparse(string path) {
        if (IsReparse(path)) throw new IOException("Путь кэширования перенаправлен: " + path);
    }

    static bool IsValid(string root) {
        if (!Directory.Exists(root)) return false;
        CheckNotReparse(root);
        var marker = Path.Combine(root, ".ready");
        if (!File.Exists(marker) || new FileInfo(marker).Length != 64) return false;
        CheckNotReparse(marker);
        if (File.ReadAllText(marker) != BundleIdentity.Sha256) return false;
        foreach (var member in Required) {
            var segments = member.Split('/');
            string path = root;
            for (int i = 0; i < segments.Length; i++) {
                path = Path.Combine(path, segments[i]);
                if (i == segments.Length - 1) {
                    if (!File.Exists(path) || new FileInfo(path).Length == 0) return false;
                } else if (!Directory.Exists(path)) return false;
                CheckNotReparse(path);
            }
        }
        return true;
    }

    static string FindCache() {
        var parent = CacheParent();
        if (!Directory.Exists(parent)) return null;
        CheckNotReparse(Path.GetDirectoryName(parent));
        CheckNotReparse(parent);
        var root = CachePath();
        return IsValid(root) ? root : null;
    }

    static Stream OpenBundle() {
        var stream = typeof(MeshCoreLauncher).Assembly.GetManifestResourceStream("bundle.zip");
        if (stream == null) throw new InvalidDataException("В EXE нет встроенного движка.");
        return stream;
    }

    static void VerifyEmbeddedBundle() {
        using (var stream = OpenBundle())
        using (var sha = SHA256.Create()) {
            var fingerprint = BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
            if (fingerprint != BundleIdentity.Sha256) throw new InvalidDataException("Проверка встроенного движка не прошла.");
        }
    }

    static FileStream OpenLock(string lockPath) {
        for (int attempt = 0; attempt < 120; attempt++) {
            if (File.Exists(lockPath)) CheckNotReparse(lockPath);
            try { return new FileStream(lockPath, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None); }
            catch (IOException) { Thread.Sleep(250); }
        }
        throw new IOException("Другая копия MeshCore ещё подготавливает движок. Повторите запуск.");
    }

    static string PrepareCache() {
        var root = CachePath();
        var parent = CacheParent();
        var appData = Path.GetDirectoryName(parent);
        Directory.CreateDirectory(appData);
        CheckNotReparse(appData);
        Directory.CreateDirectory(parent);
        CheckNotReparse(parent);
        using (OpenLock(root + ".lock")) {
            if (IsValid(root)) return root; // Another launch finished while we waited.
            VerifyEmbeddedBundle();
            var staging = root + ".staging-" + Guid.NewGuid().ToString("N");
            Directory.CreateDirectory(staging);
            using (var stream = OpenBundle())
            using (var archive = new ZipArchive(stream, ZipArchiveMode.Read)) {
                foreach (var entry in archive.Entries) {
                    string path = staging;
                    foreach (var segment in entry.FullName.Replace((char)92, '/').Split('/')) {
                        if (segment.Length == 0 || segment == "." || segment == ".." ||
                            segment.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 || segment.IndexOf(':') >= 0 ||
                            segment.EndsWith(".") || segment.EndsWith(" "))
                            throw new InvalidDataException("Некорректный путь внутри встроенного движка.");
                        path = Path.Combine(path, segment);
                    }
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    using (var source = entry.Open())
                    using (var target = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                        source.CopyTo(target);
                }
            }
            File.WriteAllText(Path.Combine(staging, ".ready"), BundleIdentity.Sha256);
            if (!IsValid(staging)) throw new InvalidDataException("В кэше не хватает файлов движка.");
            if (IsValid(root)) return root; // Another process already published a good cache.
            // Don't recursively erase an old directory: it might still be held
            // by another process or contain files not created by this launch.
            if (Directory.Exists(root)) {
                CheckNotReparse(root);
                Directory.Move(root, root + ".invalid-" + Guid.NewGuid().ToString("N"));
            }
            Directory.Move(staging, root);
            return root;
        }
    }

    static string PrepareWithFeedback() {
        using (var splash = new Form())
        using (var timer = new System.Windows.Forms.Timer()) {
            splash.Text = "MeshCore OTA";
            splash.StartPosition = FormStartPosition.CenterScreen;
            splash.ClientSize = new System.Drawing.Size(435, 92);
            splash.FormBorderStyle = FormBorderStyle.FixedDialog;
            splash.MaximizeBox = false;
            splash.MinimizeBox = false;
            var text = new Label { Left = 18, Top = 14, AutoSize = true, Text = "Первый запуск: подготавливаю движок…" };
            var bar = new ProgressBar { Left = 18, Top = 45, Width = 397, Height = 18, Style = ProgressBarStyle.Marquee };
            splash.Controls.Add(text);
            splash.Controls.Add(bar);
            Task<string> work = null;
            splash.Shown += delegate {
                work = Task.Factory.StartNew<string>(new Func<string>(PrepareCache), CancellationToken.None, TaskCreationOptions.None, TaskScheduler.Default);
                timer.Start();
            };
            timer.Interval = 80;
            timer.Tick += delegate { if (work != null && work.IsCompleted) { timer.Stop(); splash.Close(); } };
            splash.ShowDialog();
            if (work == null || !work.IsCompleted)
                throw new OperationCanceledException("Подготовка отменена. Запустите приложение ещё раз.");
            return work.GetAwaiter().GetResult();
        }
    }
}
