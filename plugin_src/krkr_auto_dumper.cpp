#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <objidl.h>
#include <stdint.h>
#include <stdio.h>
#include <wchar.h>
#include <string>
#include <vector>
#include <fstream>
#include <map>

typedef wchar_t tjs_char;
typedef int32_t tjs_int32;
typedef uint32_t tjs_uint32;
typedef uint64_t tjs_uint64;
typedef uint32_t tjs_uint;

#define TJS_INTF_METHOD __stdcall

struct tTJSVariantString;
struct ttstr {
    tTJSVariantString* Ptr;
};

struct tTVPXP3ExtractionFilterInfo {
    tjs_uint SizeOfSelf;
    tjs_uint64 Offset;
    void* Buffer;
    tjs_uint BufferSize;
    tjs_uint32 FileHash;
};

typedef void (__stdcall* tTVPXP3ArchiveExtractionFilter)(tTVPXP3ExtractionFilterInfo* info);
typedef void (__stdcall* PFN_TVPSetXP3ArchiveExtractionFilter)(tTVPXP3ArchiveExtractionFilter filter);

struct iTVPFunctionExporter {
    virtual bool TJS_INTF_METHOD QueryFunctions(const tjs_char** name, void** function, tjs_uint count) = 0;
    virtual bool TJS_INTF_METHOD QueryFunctionsByNarrowString(const char** name, void** function, tjs_uint count) = 0;
};

typedef HRESULT (__stdcall* PFN_V2Link)(iTVPFunctionExporter* exporter);

static volatile iTVPFunctionExporter* g_capturedExporter = nullptr;
static tTVPXP3ArchiveExtractionFilter* g_pGlobalFilterVar = nullptr;
static void* g_setFilterFuncAddr = nullptr;

typedef FARPROC (WINAPI* PFN_GetProcAddress)(HMODULE hModule, LPCSTR lpProcName);
static PFN_GetProcAddress g_origGetProcAddress = nullptr;
static std::map<HMODULE, PFN_V2Link> g_origV2LinkMap;
static __declspec(thread) HMODULE tls_currentHookModule = nullptr;

static tTVPXP3ArchiveExtractionFilter* FindGlobalFilterPointer(void* fnAddr) {
    if (!fnAddr) return nullptr;
    const uint8_t* p = reinterpret_cast<const uint8_t*>(fnAddr);
    for (int i = 0; i < 24; ++i) {
        if (p[i] == 0xA3) {
            return *reinterpret_cast<tTVPXP3ArchiveExtractionFilter* const*>(p + i + 1);
        }
        if (p[i] == 0x89 && (p[i + 1] & 0xC7) == 0x05) {
            return *reinterpret_cast<tTVPXP3ArchiveExtractionFilter* const*>(p + i + 2);
        }
    }
    return nullptr;
}

static PFN_V2Link g_origEmoteV2Link = nullptr;

static HRESULT __stdcall HookedEmoteV2Link(iTVPFunctionExporter* exporter) {
    if (exporter && !g_capturedExporter) {
        g_capturedExporter = exporter;
        const char* names[] = {
            "void ::TVPSetXP3ArchiveExtractionFilter(tTVPXP3ArchiveExtractionFilter)"
        };
        void* funcs[1] = { nullptr };
        if (exporter->QueryFunctionsByNarrowString(names, funcs, 1) && funcs[0]) {
            g_setFilterFuncAddr = funcs[0];
            g_pGlobalFilterVar = FindGlobalFilterPointer(funcs[0]);
        }
    }
    return g_origEmoteV2Link ? g_origEmoteV2Link(exporter) : E_FAIL;
}

static FARPROC WINAPI HookedGetProcAddress(HMODULE hModule, LPCSTR lpProcName) {
    FARPROC proc = g_origGetProcAddress(hModule, lpProcName);
    if (proc && lpProcName && ((uintptr_t)lpProcName > 0xFFFF)) {
        if (strcmp(lpProcName, "V2Link") == 0) {
            HMODULE hEmote = GetModuleHandleW(L"emotedriver.dll");
            if (hEmote && hModule == hEmote && !g_origEmoteV2Link) {
                g_origEmoteV2Link = reinterpret_cast<PFN_V2Link>(proc);
                return reinterpret_cast<FARPROC>(&HookedEmoteV2Link);
            }
        }
    }
    return proc;
}

static void InstallIATHookGetProcAddress() {
    HMODULE hExe = GetModuleHandleW(nullptr);
    if (!hExe) return;

    auto* dos = reinterpret_cast<PIMAGE_DOS_HEADER>(hExe);
    if (dos->e_magic != IMAGE_DOS_SIGNATURE) return;
    auto* nt = reinterpret_cast<PIMAGE_NT_HEADERS>(reinterpret_cast<uint8_t*>(hExe) + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE) return;

    DWORD importRva = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT].VirtualAddress;
    if (!importRva) return;

    auto* impDesc = reinterpret_cast<PIMAGE_IMPORT_DESCRIPTOR>(reinterpret_cast<uint8_t*>(hExe) + importRva);
    for (; impDesc->Name; ++impDesc) {
        const char* dllName = reinterpret_cast<const char*>(reinterpret_cast<uint8_t*>(hExe) + impDesc->Name);
        if (_stricmp(dllName, "kernel32.dll") != 0) continue;

        auto* origFirstThunk = reinterpret_cast<PIMAGE_THUNK_DATA>(reinterpret_cast<uint8_t*>(hExe) + impDesc->OriginalFirstThunk);
        auto* firstThunk = reinterpret_cast<PIMAGE_THUNK_DATA>(reinterpret_cast<uint8_t*>(hExe) + impDesc->FirstThunk);

        for (; origFirstThunk->u1.AddressOfData; ++origFirstThunk, ++firstThunk) {
            if (IMAGE_SNAP_BY_ORDINAL(origFirstThunk->u1.Ordinal)) continue;
            auto* importByName = reinterpret_cast<PIMAGE_IMPORT_BY_NAME>(
                reinterpret_cast<uint8_t*>(hExe) + origFirstThunk->u1.AddressOfData
            );
            if (strcmp(reinterpret_cast<const char*>(importByName->Name), "GetProcAddress") == 0) {
                DWORD oldProt = 0;
                if (VirtualProtect(&firstThunk->u1.Function, sizeof(ULONG_PTR), PAGE_READWRITE, &oldProt)) {
                    g_origGetProcAddress = reinterpret_cast<PFN_GetProcAddress>(firstThunk->u1.Function);
                    firstThunk->u1.Function = reinterpret_cast<ULONG_PTR>(&HookedGetProcAddress);
                    VirtualProtect(&firstThunk->u1.Function, sizeof(ULONG_PTR), oldProt, &oldProt);
                }
                return;
            }
        }
    }
}

static void LogToFile(const std::wstring& dumpDir, const std::wstring& msg) {
    std::wstring logPath = dumpDir + L"\\auto_dumper.log";
    HANDLE hFile = CreateFileW(logPath.c_str(), FILE_APPEND_DATA, FILE_SHARE_READ, nullptr,
                               OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (hFile != INVALID_HANDLE_VALUE) {
        int needed = WideCharToMultiByte(CP_UTF8, 0, msg.c_str(), -1, nullptr, 0, nullptr, nullptr);
        if (needed > 1) {
            std::string utf8(needed - 1, '\0');
            WideCharToMultiByte(CP_UTF8, 0, msg.c_str(), -1, &utf8[0], needed, nullptr, nullptr);
            utf8 += "\r\n";
            DWORD written = 0;
            WriteFile(hFile, utf8.data(), (DWORD)utf8.size(), &written, nullptr);
        }
        CloseHandle(hFile);
    }
}

static bool EnsureDirectoryTree(const std::wstring& dirPath) {
    if (dirPath.empty()) return false;
    DWORD attr = GetFileAttributesW(dirPath.c_str());
    if (attr != INVALID_FILE_ATTRIBUTES && (attr & FILE_ATTRIBUTE_DIRECTORY)) return true;
    size_t pos = dirPath.find_last_of(L"\\/");
    if (pos != std::wstring::npos && pos > 0) {
        if (!(pos == 2 && dirPath[1] == L':')) {
            EnsureDirectoryTree(dirPath.substr(0, pos));
        }
    }
    return CreateDirectoryW(dirPath.c_str(), nullptr) != 0 || GetLastError() == ERROR_ALREADY_EXISTS;
}

static void WriteDoneFlag(const std::wstring& dumpDir, uint32_t oggCount, uint32_t scnCount) {
    std::wstring flagPath = dumpDir + L"\\DUMP_DONE.flag";
    HANDLE hFlag = CreateFileW(flagPath.c_str(), GENERIC_WRITE, 0, nullptr,
                               CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (hFlag != INVALID_HANDLE_VALUE) {
        char buf[256];
        int len = _snprintf_s(buf, sizeof(buf), _TRUNCATE,
                              "{\"status\":\"done\",\"ogg_count\":%u,\"scn_count\":%u}\n",
                              oggCount, scnCount);
        if (len > 0) {
            DWORD written = 0;
            WriteFile(hFlag, buf, (DWORD)len, &written, nullptr);
        }
        FlushFileBuffers(hFlag);
        CloseHandle(hFlag);
    }
}

static DWORD WINAPI DumperWorkerThread(LPVOID lpParam) {
    std::wstring* pDumpDir = reinterpret_cast<std::wstring*>(lpParam);
    std::wstring dumpDir = *pDumpDir;
    delete pDumpDir;

    EnsureDirectoryTree(dumpDir);
    LogToFile(dumpDir, L"version.dll loaded. Waiting for game extraction filter pointer...");

    tTVPXP3ArchiveExtractionFilter gameFilter = nullptr;
    for (int i = 0; i < 200; ++i) {
        if (g_pGlobalFilterVar && *g_pGlobalFilterVar != nullptr) {
            gameFilter = *g_pGlobalFilterVar;
            break;
        }
        Sleep(100);
    }

    if (!gameFilter) {
        wchar_t errBuf[160];
        swprintf_s(errBuf, 160, L"ERROR: gameFilter not found (setFn=0x%p, globalVar=0x%p).", g_setFilterFuncAddr, (void*)g_pGlobalFilterVar);
        LogToFile(dumpDir, errBuf);
        return 1;
    }

    wchar_t ptrMsg[128];
    swprintf_s(ptrMsg, 128, L"Captured game extraction filter at 0x%p! Decrypting dumped files...", (void*)gameFilter);
    LogToFile(dumpDir, ptrMsg);

    std::wstring manifestPath = dumpDir + L"\\manifest.txt";
    std::ifstream ifs(manifestPath, std::ios::binary);
    uint32_t oggCount = 0;
    uint32_t scnCount = 0;

    if (ifs.is_open()) {
        std::string line;
        while (std::getline(ifs, line)) {
            while (!line.empty() && (line.back() == '\r' || line.back() == '\n')) line.pop_back();
            if (line.empty()) continue;

            size_t p1 = line.find('|');
            size_t p2 = (p1 != std::string::npos) ? line.find('|', p1 + 1) : std::string::npos;
            if (p1 == std::string::npos || p2 == std::string::npos) continue;

            std::string arcUtf8 = line.substr(0, p1);
            std::string entryUtf8 = line.substr(p1 + 1, p2 - p1 - 1);
            uint32_t adlr = static_cast<uint32_t>(strtoul(line.substr(p2 + 1).c_str(), nullptr, 16));

            std::wstring arc(arcUtf8.begin(), arcUtf8.end());
            std::wstring entry(entryUtf8.begin(), entryUtf8.end());
            std::wstring rawPath = dumpDir + L"\\raw\\" + arc + L"\\" + entry;

            HANDLE hIn = CreateFileW(rawPath.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr,
                                     OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
            if (hIn == INVALID_HANDLE_VALUE) continue;

            LARGE_INTEGER fsize;
            if (!GetFileSizeEx(hIn, &fsize) || fsize.QuadPart <= 4 || fsize.QuadPart > 128 * 1024 * 1024) {
                CloseHandle(hIn);
                continue;
            }

            std::vector<uint8_t> buf(static_cast<size_t>(fsize.QuadPart));
            DWORD readBytes = 0;
            if (!ReadFile(hIn, buf.data(), static_cast<DWORD>(buf.size()), &readBytes, nullptr) || readBytes != buf.size()) {
                CloseHandle(hIn);
                continue;
            }
            CloseHandle(hIn);

            tTVPXP3ExtractionFilterInfo info;
            info.SizeOfSelf = sizeof(tTVPXP3ExtractionFilterInfo);
            info.Offset = 0;
            info.Buffer = buf.data();
            info.BufferSize = static_cast<tjs_uint>(buf.size());
            info.FileHash = adlr;
            gameFilter(&info);

            std::wstring dstPath;
            bool isOgg = false, isScn = false;
            if (buf[0] == 'O' && buf[1] == 'g' && buf[2] == 'g' && buf[3] == 'S') {
                isOgg = true;
                dstPath = dumpDir + L"\\voice\\" + entry + L".ogg";
            } else if ((buf[0] == 'P' && buf[1] == 'S' && buf[2] == 'B' && buf[3] == 0) ||
                       (buf[0] == 'M' && buf[1] == 'D' && buf[2] == 'F' && buf[3] == 0)) {
                isScn = true;
                dstPath = dumpDir + L"\\scn\\" + entry + L".scn";
            } else {
                continue;
            }

            size_t slashPos = dstPath.find_last_of(L"\\/");
            if (slashPos != std::wstring::npos) EnsureDirectoryTree(dstPath.substr(0, slashPos));

            HANDLE hOut = CreateFileW(dstPath.c_str(), GENERIC_WRITE, 0, nullptr,
                                      CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
            if (hOut != INVALID_HANDLE_VALUE) {
                DWORD written = 0;
                if (WriteFile(hOut, buf.data(), static_cast<DWORD>(buf.size()), &written, nullptr) && written == buf.size()) {
                    if (isOgg) ++oggCount;
                    else if (isScn) ++scnCount;
                    if (((oggCount + scnCount) % 200) == 0) {
                        wchar_t prog[96];
                        swprintf_s(prog, 96, L"PROGRESS: ogg=%u, scn=%u", oggCount, scnCount);
                        LogToFile(dumpDir, prog);
                    }
                }
                CloseHandle(hOut);
            }
        }
    }

    wchar_t summary[128];
    swprintf_s(summary, 128, L"Decryption complete: ogg=%u, scn=%u. Writing DUMP_DONE.flag.", oggCount, scnCount);
    LogToFile(dumpDir, summary);

    WriteDoneFlag(dumpDir, oggCount, scnCount);
    ExitProcess(0);
    return 0;
}

static HMODULE g_hOrigEmote = nullptr;

extern "C" HRESULT __stdcall V2Link(iTVPFunctionExporter* exporter) {
    if (exporter && !g_capturedExporter) {
        g_capturedExporter = exporter;
        const char* names[] = {
            "void ::TVPSetXP3ArchiveExtractionFilter(tTVPXP3ArchiveExtractionFilter)"
        };
        void* funcs[1] = { nullptr };
        if (exporter->QueryFunctionsByNarrowString(names, funcs, 1) && funcs[0]) {
            g_setFilterFuncAddr = funcs[0];
            g_pGlobalFilterVar = FindGlobalFilterPointer(funcs[0]);
        }
    }
    if (!g_hOrigEmote) {
        g_hOrigEmote = LoadLibraryW(L"emotedriver_orig.dll");
    }
    if (g_hOrigEmote) {
        auto origLink = reinterpret_cast<PFN_V2Link>(GetProcAddress(g_hOrigEmote, "V2Link"));
        if (origLink) return origLink(exporter);
    }
    return S_OK;
}

extern "C" HRESULT __stdcall V2Unlink() {
    if (g_hOrigEmote) {
        typedef HRESULT (__stdcall* PFN_V2Unlink)();
        auto origUnlink = reinterpret_cast<PFN_V2Unlink>(GetProcAddress(g_hOrigEmote, "V2Unlink"));
        if (origUnlink) return origUnlink();
    }
    return S_OK;
}

BOOL APIENTRY DllMain(HMODULE hModule, DWORD ul_reason_for_call, LPVOID lpReserved) {
    (void)lpReserved;
    if (ul_reason_for_call == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(hModule);
        wchar_t envBuf[32768] = { 0 };
        DWORD len = GetEnvironmentVariableW(L"NEKO_DUMP_DIR", envBuf, 32768);
        if (len > 0 && len < 32768) {
            std::wstring* dumpDir = new std::wstring(envBuf);
            CreateThread(nullptr, 0, DumperWorkerThread, dumpDir, 0, nullptr);
        }
    }
    return TRUE;
}