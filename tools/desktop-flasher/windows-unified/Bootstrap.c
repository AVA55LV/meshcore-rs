/* Native front door for Windows 7 SP1 and later; no CRT or managed imports.
 * x86 MSVC: cl /nologo /O1 /GS- /utf-8 /c Bootstrap.c
 * link /nologo /MACHINE:X86 /ENTRY:BootstrapEntry /SUBSYSTEM:WINDOWS,6.01
 *      /NODEFAULTLIB Bootstrap.obj Engine.res kernel32.lib user32.lib advapi32.lib
 * Engine.res embeds the signed managed launcher, if signing is enabled,
 * as RCDATA 201. This bootstrap does not install dependencies or elevate.
 */
#define WIN32_LEAN_AND_MEAN
#define _WIN32_WINNT 0x0601
#include <windows.h>
#include <wincrypt.h>

#define CAP 32768u
#define BLOCK 4096u
static WCHAR outer[CAP], base[CAP], path[CAP], tmp[CAP], cmd[CAP];
static BYTE block[BLOCK];

static BOOL append(WCHAR *dest, const WCHAR *src)
{
    DWORD n = 0;
    while (n < CAP && dest[n]) ++n;
    if (n == CAP) return FALSE;
    while (*src && n < CAP - 1) dest[n++] = *src++;
    dest[n] = 0;
    return !*src;
}

static BOOL hex(WCHAR *dest, BYTE *bytes, DWORD len)
{
    static const WCHAR alphabet[] = L"0123456789abcdef";
    WCHAR v[3];
    DWORD i;
    v[2] = 0;
    for (i = 0; i < len; ++i) {
        v[0] = alphabet[bytes[i] >> 4];
        v[1] = alphabet[bytes[i] & 15];
        if (!append(dest, v)) return FALSE;
    }
    return TRUE;
}

static BOOL net45_view(REGSAM view)
{
    HKEY key;
    DWORD rel = 0, len = sizeof rel, type = 0;
    LONG rc;
    if (RegOpenKeyExW(HKEY_LOCAL_MACHINE,
        L"SOFTWARE\\Microsoft\\NET Framework Setup\\NDP\\v4\\Full",
        0, KEY_QUERY_VALUE | view, &key) != ERROR_SUCCESS) return FALSE;
    rc = RegQueryValueExW(key, L"Release", NULL, &type, (BYTE *)&rel, &len);
    RegCloseKey(key);
    return rc == ERROR_SUCCESS && type == REG_DWORD && len == sizeof rel && rel >= 378389u;
}

static BOOL digest(const BYTE *data, DWORD size, BYTE *out)
{
    HCRYPTPROV provider = 0;
    HCRYPTHASH hash = 0;
    BOOL ok = FALSE;
    DWORD len = 32;
    if (CryptAcquireContextW(&provider, NULL, NULL, PROV_RSA_AES, CRYPT_VERIFYCONTEXT)) {
        if (CryptCreateHash(provider, CALG_SHA_256, 0, 0, &hash)) {
            ok = CryptHashData(hash, data, size, 0) &&
                 CryptGetHashParam(hash, HP_HASHVAL, out, &len, 0) && len == 32;
            CryptDestroyHash(hash);
        }
        CryptReleaseContext(provider, 0);
    }
    return ok;
}

static BOOL dir_no_reparse(const WCHAR *name, BOOL create)
{
    DWORD attr;
    if (create && !CreateDirectoryW(name, NULL) && GetLastError() != ERROR_ALREADY_EXISTS)
        return FALSE;
    attr = GetFileAttributesW(name);
    return attr != INVALID_FILE_ATTRIBUTES && (attr & FILE_ATTRIBUTE_DIRECTORY) &&
           !(attr & FILE_ATTRIBUTE_REPARSE_POINT);
}

/* Open with no share-delete or share-write; retain through CreateProcess to
 * avoid accidentally running a concurrently replaced final cache file. */
static HANDLE verified_open(const WCHAR *name, const BYTE *data, DWORD size,
                            DWORD *reason)
{
    BY_HANDLE_FILE_INFORMATION info;
    HANDLE h;
    DWORD pos = 0, got, need, i;
    h = CreateFileW(name, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING,
                    FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_SEQUENTIAL_SCAN, NULL);
    if (h == INVALID_HANDLE_VALUE) { *reason = GetLastError(); return h; }
    *reason = ERROR_INVALID_DATA;
    if (!GetFileInformationByHandle(h, &info) ||
        (info.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT)) ||
        info.nNumberOfLinks != 1 || info.nFileSizeHigh || info.nFileSizeLow != size) goto bad;
    while (pos < size) {
        need = size - pos;
        if (need > BLOCK) need = BLOCK;
        if (!ReadFile(h, block, need, &got, NULL) || got != need) goto bad;
        for (i = 0; i < got; ++i)
            if (data[pos+i] != block[i]) goto bad;
        pos += got;
    }
    *reason = ERROR_SUCCESS;
    return h;
bad:
    CloseHandle(h);
    return INVALID_HANDLE_VALUE;
}

static HANDLE materialize(const BYTE *data, DWORD size)
{
    HANDLE h, verified;
    BYTE hash[32];
    DWORD n, why, wrote, retry, seq[3];
    BOOL ok;
    n = GetEnvironmentVariableW(L"LOCALAPPDATA", base, CAP);
    if (!n || n >= CAP || n < 3 || base[1] != L':' || base[2] != L'\\' ||
        !dir_no_reparse(base, FALSE) || !digest(data, size, hash) ||
        !append(base, L"\\MeshCoreOTA") || !dir_no_reparse(base, TRUE) ||
        !append(base, L"\\v1-") || !hex(base, hash, 32) || !dir_no_reparse(base, TRUE) ||
        !append(path, base) || !append(path, L"\\MeshCore.Host.exe"))
        return INVALID_HANDLE_VALUE;
    verified = verified_open(path, data, size, &why);
    if (verified != INVALID_HANDLE_VALUE) return verified;
    if (why != ERROR_FILE_NOT_FOUND && why != ERROR_INVALID_DATA)
        return INVALID_HANDLE_VALUE;
    seq[0] = GetCurrentProcessId();
    seq[1] = GetTickCount();
    for (retry = 0; retry < 16; ++retry) {
        seq[2] = retry;
        tmp[0] = 0;
        if (!append(tmp, base) || !append(tmp, L"\\pending-") ||
            !hex(tmp, (BYTE *)seq, sizeof seq) || !append(tmp, L".tmp"))
            return INVALID_HANDLE_VALUE;
        h = CreateFileW(tmp, GENERIC_WRITE, 0, NULL, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, NULL);
        if (h != INVALID_HANDLE_VALUE) break;
        if (GetLastError() != ERROR_FILE_EXISTS) return INVALID_HANDLE_VALUE;
    }
    if (retry == 16) return INVALID_HANDLE_VALUE;
    ok = WriteFile(h, data, size, &wrote, NULL) && size == wrote && FlushFileBuffers(h);
    CloseHandle(h);
    if (ok) {
        /* Publish from this same directory, then always verify the final name.
         * A concurrently verified instance may have published it first. */
        MoveFileExW(tmp, path, MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH);
    }
    DeleteFileW(tmp);
    return ok ? verified_open(path, data, size, &why) : INVALID_HANDLE_VALUE;
}

static const WCHAR *command_tail(void)
{
    const WCHAR *p = GetCommandLineW();
    BOOL quoted = FALSE;
    while (*p == L' ' || *p == L'\t') ++p;
    while (*p) {
        if (*p == L'"') quoted = !quoted;
        else if (!quoted && (*p == L' ' || *p == L'\t')) break;
        ++p;
    }
    return p;
}

static void fail(const WCHAR *message, UINT code)
{
    MessageBoxW(NULL, message, L"MeshCore OTA", MB_OK | MB_ICONERROR);
    ExitProcess(code);
}

void WINAPI BootstrapEntry(void)
{
    static STARTUPINFOW si;
    static PROCESS_INFORMATION pi;
    HMODULE self = GetModuleHandleW(NULL);
    HRSRC res;
    HGLOBAL loaded;
    const BYTE *data;
    HANDLE guard;
    DWORD n, size, code = 1;
    if (!net45_view(KEY_WOW64_32KEY) && !net45_view(KEY_WOW64_64KEY) && !net45_view(0))
        fail(L"Для запуска MeshCore OTA нужен Microsoft .NET Framework 4.5 или новее. "
             L"На Windows 7 сначала установите SP1, затем .NET Framework 4.8 с сайта Microsoft "
             L"или через администратора и снова откройте приложение.", 10);
    n = GetModuleFileNameW(self, outer, CAP);
    res = FindResourceW(self, MAKEINTRESOURCEW(201), MAKEINTRESOURCEW(10));
    size = res ? SizeofResource(self, res) : 0;
    loaded = size ? LoadResource(self, res) : NULL;
    data = loaded ? (const BYTE *)LockResource(loaded) : NULL;
    if (!n || n >= CAP || !data || !size)
        fail(L"Файл MeshCore OTA неполный или повреждён. Скачайте его заново из официального релиза.", 11);
    guard = materialize(data, size);
    if (guard == INVALID_HANDLE_VALUE)
        fail(L"Не удалось сохранить или проверить компоненты в локальной папке пользователя. "
             L"Проверьте свободное место и права на папку %LOCALAPPDATA%\\MeshCoreOTA.", 12);
    si.cb = sizeof si;
    if (!SetEnvironmentVariableW(L"MESHCORE_OTA_OUTER_EXE", outer) ||
        !append(cmd, L"\"") || !append(cmd, path) || !append(cmd, L"\"") ||
        !append(cmd, command_tail()) ||
        !CreateProcessW(path, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) {
        CloseHandle(guard);
        fail(L"Не удалось запустить компоненты MeshCore OTA. Проверьте установленный .NET Framework "
             L"и разрешено ли запускать приложение в этой учётной записи.", 13);
    }
    CloseHandle(guard);
    CloseHandle(pi.hThread);
    if (WaitForSingleObject(pi.hProcess, INFINITE) == WAIT_OBJECT_0)
        GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hProcess);
    ExitProcess(code);
}
