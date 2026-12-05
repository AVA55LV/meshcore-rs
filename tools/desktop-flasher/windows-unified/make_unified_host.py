"""Generate mode-aware managed host only; native bootstrap is independent."""
from pathlib import Path
import hashlib,sys
from zipfile import ZipFile, ZIP_DEFLATED
fast,legacy,modernzip,legacyzip,out=map(Path,sys.argv[1:])
out.mkdir(parents=True,exist_ok=True)
# The pinned modern runtime is reused, but the app's Python sources must match
# the newly packaged GUI. Rebuild the relevant CLI/library entries before hashing.
modern_source = modernzip
modernzip = out / 'modern-with-wifi.zip'
desktop = fast.parent
changes = {f'engine/{name}': (desktop/name).read_bytes()
           for name in ('ota_app.py','wifi_ota_page.py','firmware_library.py','firmware_catalog.py','wifi_discovery.py','usb_text_console.py','usb_flash.py','esp_backup.py')}
with ZipFile(modern_source) as original, ZipFile(modernzip, 'w', compression=ZIP_DEFLATED) as updated:
    for member in original.infolist():
        if member.filename not in changes:
            updated.writestr(member, original.read(member.filename))
    for member, content in changes.items():
        updated.writestr(member, content)
def require_replace(src,a,b,n=1):
    assert src.count(a)==n,(a,src.count(a))
    return src.replace(a,b)
s=(fast/'PortableLauncher.cs').read_text(encoding="utf-8-sig")
assert all(s.count(version)==1 for version in ('AssemblyVersion("1.5.0.0")', 'AssemblyFileVersion("1.5.0.0")', 'AssemblyInformationalVersion("1.5.0")'))
s=require_replace(s,'        bool verify = Array.IndexOf(args, "--verify-package") >= 0;', '''        bool verify = Array.IndexOf(args, "--verify-package") >= 0;
        bool legacyCheck = Array.IndexOf(args, "--legacy-check") >= 0;''')
s=require_replace(s,'''            WriteLog(log, "launcher " + Environment.Version + " " + Environment.OSVersion.Version);
            if (verify) {
                VerifyEmbeddedBundle();
                WriteLog(log, "package-ok");
                return 0;
            }''','''            OsVersion os = ReadWindowsVersion();
            Legacy = legacyCheck || os.Major < 10 || (os.Major == 10 && os.Build < 16299);
            WriteLog(log, "launcher " + Environment.Version + " Windows " + os.Major + "." + os.Minor + "." + os.Build + (Legacy ? " mode=legacy" : " mode=modern"));
            if (verify) {
                VerifyEmbeddedBundle();
                WriteLog(log, "package-ok");
                return 0;
            }
            EnsureRuntime();''')
s=require_replace(s,'GetManifestResourceStream("MeshCore.ps1")','GetManifestResourceStream(Legacy ? "MeshCore.Legacy.ps1" : "MeshCore.ps1")')
s=require_replace(s,'''        var automation = Assembly.Load("System.Management.Automation, Version=3.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35");''','''        Assembly automation;
        try { automation = Assembly.Load("System.Management.Automation, Version=3.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35"); }
        catch (Exception e) {
            throw new InvalidOperationException("Нужен Windows PowerShell 3.0 или новее. Для Windows 7 SP1 установите Microsoft Windows Management Framework 5.1; на новых Windows проверьте, включён ли Windows PowerShell.", e);
        }''')
s=require_replace(s,'var detail = error.InnerException ?? error;', 'var detail = error is TargetInvocationException && error.InnerException != null ? error.InnerException : error;')
(out/'Launcher.cs').write_text(s,encoding="utf-8")
s=(fast/'CachedEngine.cs').read_text(encoding='utf-8-sig')
s=require_replace(s,'    static readonly string[] Required = {','    static readonly string[] CommonRequired = {')
s=require_replace(s,'''        "ommesh.ico", "ommesh.png", "engine/python.exe", "engine/python311.dll",
        "engine/python311.zip", "engine/ota_app.py", "engine/nrf_flash.py", "engine/usb_text_console.py", "engine/usb_flash.py",''','''        "ommesh.ico", "ommesh.png", "engine/python.exe", "engine/ota_app.py", "engine/nrf_flash.py", "engine/usb_text_console.py", "engine/usb_flash.py",''')
s=s.replace('BundleIdentity.Sha256','BundleSha')
s=require_replace(s,'return Path.Combine(CacheParent(), "v1-" + BundleSha.Substring(0, 24));','return Path.Combine(CacheParent(), (Legacy ? "unified-legacy-v1-" : "unified-modern-v1-") + BundleSha.Substring(0, 24));')
s=require_replace(s,'        foreach (var member in Required) {','''        var required = new System.Collections.Generic.List<string>(CommonRequired);
        required.Add(Legacy ? "engine/python38.dll" : "engine/python311.dll");
        required.Add(Legacy ? "engine/python38.zip" : "engine/python311.zip");
        foreach (var member in required) {''')
start=s.index('    static Stream OpenBundle()')
end=s.index('    static void VerifyEmbeddedBundle()',start)
s=s[:start]+s[end:]
s=require_replace(s,'            File.WriteAllText(Path.Combine(staging, ".ready"), BundleSha);','''            TestEmbeddedPython(staging);
            File.WriteAllText(Path.Combine(staging, ".ready"), BundleSha);''')
(out/'CachedEngine.cs').write_text(s,encoding="utf-8")
m=(fast/'MeshCore.ps1').read_text(encoding='utf-8-sig')
l=(legacy/'MeshCore.ps1').read_text(encoding='utf-8-sig').replace('MeshCore OTA 1.5.0 Legacy (Windows 7 / 8.x)','MeshCore OTA 1.5.0 (режим совместимости)').replace('Legacy: USB и Wi-Fi, без Bluetooth LE','Режим совместимости: USB и Wi-Fi, без Bluetooth LE')
(out/'MeshCore.ps1').write_text(m,encoding='utf-8-sig')
(out/'MeshCore.Legacy.ps1').write_text(l,encoding='utf-8-sig')
(out/'BundleIdentity.cs').write_text('''internal static class BundleIdentity {
    internal const string Modern = "%s";
    internal const string Legacy = "%s";
}
''' % (hashlib.sha256(modernzip.read_bytes()).hexdigest(), hashlib.sha256(legacyzip.read_bytes()).hexdigest()),encoding="ascii")
