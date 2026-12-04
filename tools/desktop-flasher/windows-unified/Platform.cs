using System;
using System.IO;
using System.Diagnostics;
using System.Runtime.InteropServices;

internal static partial class MeshCoreLauncher
{
    static bool Legacy;
    static string BundleSha { get { return Legacy ? BundleIdentity.Legacy : BundleIdentity.Modern; } }
    static IntPtr OuterModule;

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct OsVersion {
        public int Size;
        public int Major, Minor, Build, Platform;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst=128)] public string ServicePack;
    }

    [DllImport("ntdll.dll")]
    static extern int RtlGetVersion(ref OsVersion version);

    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern IntPtr LoadLibraryExW(string filename, IntPtr reserved, uint flags);

    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern IntPtr LoadLibraryW(string filename);

    [DllImport("kernel32.dll", SetLastError=true)]
    static extern bool FreeLibrary(IntPtr module);

    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern IntPtr FindResourceW(IntPtr module, IntPtr name, IntPtr kind);

    [DllImport("kernel32.dll", SetLastError=true)]
    static extern IntPtr LoadResource(IntPtr module, IntPtr resource);

    [DllImport("kernel32.dll", SetLastError=true)]
    static extern IntPtr LockResource(IntPtr resource);

    [DllImport("kernel32.dll", SetLastError=true)]
    static extern int SizeofResource(IntPtr module, IntPtr resource);

    static OsVersion ReadWindowsVersion() {
        var v = new OsVersion();
        v.Size = Marshal.SizeOf(typeof(OsVersion));
        if (RtlGetVersion(ref v) == 0) return v;
        // Conservative fallback if the host intercepts native version query.
        var f = Environment.OSVersion.Version;
        v.Major = f.Major; v.Minor = f.Minor; v.Build = f.Build;
        return v;
    }

    static void EnsureRuntime() {
        // Old Windows may lack the Universal CRT required by both packaged
        // Python interpreters. Report it before any attempted programming.
        if (Legacy) {
            var crt = LoadLibraryW(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "ucrtbase.dll"));
            if (crt == IntPtr.Zero)
                throw new InvalidOperationException("Не найден Microsoft Universal CRT. Установите обновление Windows KB2999226 или подходящий пакет Visual C++ x86, затем запустите MeshCore снова.");
            FreeLibrary(crt);
        }
    }

    static unsafe Stream OpenBundle() {
        if (OuterModule == IntPtr.Zero) {
            string path = Environment.GetEnvironmentVariable("MESHCORE_OTA_OUTER_EXE");
            if (String.IsNullOrEmpty(path) || !Path.IsPathRooted(path) || !File.Exists(path))
                throw new InvalidDataException("Запускайте скачанный основной EXE, а не файл из кэша.");
            // Load Win32 resources only. No executable code and no DLL imports
            // from the supplied outer PE are loaded into this managed host.
            OuterModule = LoadLibraryExW(path,IntPtr.Zero,0x00000002|0x00000020);
            if (OuterModule == IntPtr.Zero)
                throw new InvalidDataException("Не удалось открыть встроенный движок основного EXE.");
        }
        IntPtr resource=FindResourceW(OuterModule,new IntPtr(Legacy?203:202),new IntPtr(10));
        if (resource==IntPtr.Zero) throw new InvalidDataException("В EXE нет движка для выбранной Windows.");
        int size=SizeofResource(OuterModule,resource);
        if (size<=0 || size>64*1024*1024) throw new InvalidDataException("Неверный размер встроенного движка.");
        IntPtr loaded=LoadResource(OuterModule,resource);
        IntPtr address=loaded==IntPtr.Zero?IntPtr.Zero:LockResource(loaded);
        if (address==IntPtr.Zero) throw new InvalidDataException("Не удалось загрузить встроенный движок.");
        // The resource mapping remains pinned once per process.
        return new UnmanagedMemoryStream((byte*)address.ToPointer(),size);
    }

    static void TestEmbeddedPython(string root) {
        try {
            var python=Path.Combine(root,"engine","python.exe");
            var psi=new ProcessStartInfo(python,"-I -V");
            psi.WorkingDirectory=Path.GetDirectoryName(python);
            psi.UseShellExecute=false;
            psi.CreateNoWindow=true;
            psi.RedirectStandardOutput=true;
            using (var probe=Process.Start(psi)) {
                if (!probe.WaitForExit(30000)) {
                    try { probe.Kill(); } catch { }
                    throw new InvalidOperationException("Движок не ответил за 30 секунд.");
                }
                if (probe.ExitCode!=0)
                    throw new InvalidOperationException("Код запуска "+probe.ExitCode+".");
                if (!probe.StandardOutput.ReadToEnd().Trim().StartsWith(Legacy ? "Python 3.8." : "Python 3.11.", StringComparison.Ordinal))
                    throw new InvalidOperationException("Обнаружена неподходящая версия встроенного Python.");
            }
        } catch (Exception e) {
            throw new InvalidOperationException("Не запустился встроенный Python. Проверьте обновления Windows, Microsoft Universal CRT и пакет Visual C++ x86. "+e.Message,e);
        }
    }
}
