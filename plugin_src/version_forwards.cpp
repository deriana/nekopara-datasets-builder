#define WIN32_LEAN_AND_MEAN
#include <windows.h>

static HMODULE GetRealVersionDll() {
    static HMODULE hMod = LoadLibraryW(L"C:\\Windows\\SysWOW64\\version.dll");
    return hMod;
}

#define FORWARD_STUB(name) \
    extern "C" __declspec(naked) void __stdcall Proxy_##name() { \
        static FARPROC p = nullptr; \
        if (!p) p = GetProcAddress(GetRealVersionDll(), #name); \
        __asm { jmp p } \
    } \
    __pragma(comment(linker, "/export:" #name "=_Proxy_" #name "@0"))

FORWARD_STUB(GetFileVersionInfoA)
FORWARD_STUB(GetFileVersionInfoByHandle)
FORWARD_STUB(GetFileVersionInfoExA)
FORWARD_STUB(GetFileVersionInfoExW)
FORWARD_STUB(GetFileVersionInfoSizeA)
FORWARD_STUB(GetFileVersionInfoSizeExA)
FORWARD_STUB(GetFileVersionInfoSizeExW)
FORWARD_STUB(GetFileVersionInfoSizeW)
FORWARD_STUB(GetFileVersionInfoW)
FORWARD_STUB(VerFindFileA)
FORWARD_STUB(VerFindFileW)
FORWARD_STUB(VerInstallFileA)
FORWARD_STUB(VerInstallFileW)
FORWARD_STUB(VerLanguageNameA)
FORWARD_STUB(VerLanguageNameW)
FORWARD_STUB(VerQueryValueA)
FORWARD_STUB(VerQueryValueW)
