/* REFramework plugin for the verified Steam 22377325 Windows build. */
#define WIN32_LEAN_AND_MEAN
#define _WIN32_WINNT 0x0601
#include <windows.h>
#include <hidsdi.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <reframework/API.h>

#define REPORT_SIZE 48
#define AUDIO_DISABLE 0x02
#define RUMBLE_COMPATIBLE 0x01
#define RUMBLE_COMPATIBLE_V2 0x04
#define REPORT_FLAG2 39
#define WRITE_FILE_IAT_RVA 0x079a9370
#define SHOT_MODE_VERSION 2
#define MAX_LEASE_MS 11000

struct bridge_state {
    volatile LONG64 last_report_ms;
    volatile LONG64 play_until_ms;
    volatile LONG64 shot_until_ms;
    volatile LONG64 version;
};

typedef BOOL(WINAPI *write_file_fn)(HANDLE, LPCVOID, DWORD, LPDWORD, LPOVERLAPPED);
static write_file_fn original_write_file;
static struct bridge_state *bridge;
static HANDLE bridge_mapping;
static const REFrameworkPluginFunctions *framework;
static volatile LONG reported_sync;
static volatile LONG reported_async;

static BOOL WINAPI write_report(HANDLE handle, LPCVOID buffer, DWORD size,
                               LPDWORD written, LPOVERLAPPED overlapped)
{
    const unsigned char *report = buffer;
    if (!report || size != REPORT_SIZE || report[0] != 2 || !(report[1] & AUDIO_DISABLE))
        return original_write_file(handle, buffer, size, written, overlapped);

    DWORD incoming_error = GetLastError();
    HIDD_ATTRIBUTES attributes = {.Size = sizeof(attributes)};
    BOOL dualsense = HidD_GetAttributes(handle, &attributes) &&
                     attributes.VendorID == 0x054c && attributes.ProductID == 0x0ce6;
    if (!dualsense) {
        SetLastError(incoming_error);
        return original_write_file(handle, buffer, size, written, overlapped);
    }

    if (overlapped) {
        if (InterlockedExchange(&reported_async, 1) == 0)
            framework->log_info("[RE4-DualSense/Mode] observed an asynchronous DualSense write");
        SetLastError(incoming_error);
        return original_write_file(handle, buffer, size, written, overlapped);
    }

    if (InterlockedExchange(&reported_sync, 1) == 0)
        framework->log_info("[RE4-DualSense/Mode] observed a synchronous DualSense write");
    LONG64 now = (LONG64)GetTickCount64();
    InterlockedExchange64(&bridge->last_report_ms, now);
    LONG64 end = InterlockedCompareExchange64(&bridge->play_until_ms, 0, 0);
    LONG64 shot_end = InterlockedCompareExchange64(&bridge->shot_until_ms, 0, 0);
    BOOL legacy = (report[1] & RUMBLE_COMPATIBLE) || (report[REPORT_FLAG2] & RUMBLE_COMPATIBLE_V2);
    BOOL replace = legacy && shot_end > now && shot_end - now <= MAX_LEASE_MS;
    if (end > now && end - now <= MAX_LEASE_MS && (replace || (report[3] == 0 && report[4] == 0))) {
        /* Synchronous writes allow a temporary buffer. Preserve trigger,
           lightbar and other fields. Only a recognized shot can take over
           active compatible vibration. */
        unsigned char copy[REPORT_SIZE];
        memcpy(copy, report, sizeof(copy));
        if (replace) {
            copy[3] = 0;
            copy[4] = 0;
        }
        copy[1] &= (unsigned char)~(RUMBLE_COMPATIBLE | AUDIO_DISABLE);
        copy[REPORT_FLAG2] &= (unsigned char)~RUMBLE_COMPATIBLE_V2;
        SetLastError(incoming_error);
        return original_write_file(handle, copy, size, written, NULL);
    }

    SetLastError(incoming_error);
    return original_write_file(handle, buffer, size, written, overlapped);
}

__declspec(dllexport) void reframework_plugin_required_version(REFrameworkPluginVersion *version)
{
    version->major = REFRAMEWORK_PLUGIN_VERSION_MAJOR;
    version->minor = REFRAMEWORK_PLUGIN_VERSION_MINOR;
    version->patch = REFRAMEWORK_PLUGIN_VERSION_PATCH;
    version->game_name = "RE4";
}

__declspec(dllexport) bool reframework_plugin_initialize(const REFrameworkPluginInitializeParam *param)
{
    framework = param->functions;
    unsigned char *base = (unsigned char *)GetModuleHandleW(NULL);
    const IMAGE_DOS_HEADER *dos = (const IMAGE_DOS_HEADER *)base;
    const IMAGE_NT_HEADERS64 *nt = (const IMAGE_NT_HEADERS64 *)(base + dos->e_lfanew);
    if (dos->e_magic != IMAGE_DOS_SIGNATURE || nt->Signature != IMAGE_NT_SIGNATURE ||
        nt->OptionalHeader.SizeOfImage != 0x0e405000 || nt->OptionalHeader.CheckSum != 0x0dee3479) {
        framework->log_warn("[RE4-DualSense/Mode] unsupported executable");
        return false;
    }

    PVOID volatile *slot = (PVOID volatile *)(base + WRITE_FILE_IAT_RVA);
    original_write_file = WriteFile;
    if (*slot != (PVOID)original_write_file) {
        framework->log_warn("[RE4-DualSense/Mode] WriteFile import differs; left it untouched");
        return false;
    }

    wchar_t name[64];
    swprintf(name, sizeof(name) / sizeof(*name), L"Local\\RE4DualSenseHD-%lu", GetCurrentProcessId());
    bridge_mapping = CreateFileMappingW(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE, 0, sizeof(*bridge), name);
    if (!bridge_mapping) return false;
    bridge = MapViewOfFile(bridge_mapping, FILE_MAP_WRITE, 0, 0, sizeof(*bridge));
    if (!bridge) {
        CloseHandle(bridge_mapping);
        return false;
    }
    InterlockedExchange64(&bridge->version, SHOT_MODE_VERSION);

    HMODULE plugin;
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                            (LPCWSTR)write_report, &plugin)) {
        UnmapViewOfFile(bridge);
        CloseHandle(bridge_mapping);
        return false;
    }

    DWORD protection;
    if (!VirtualProtect((LPVOID)slot, sizeof(*slot), PAGE_READWRITE, &protection)) {
        UnmapViewOfFile(bridge);
        CloseHandle(bridge_mapping);
        return false;
    }
    BOOL installed = InterlockedCompareExchangePointer(slot, (PVOID)write_report,
        (PVOID)original_write_file) == (PVOID)original_write_file;
    DWORD unused;
    VirtualProtect((LPVOID)slot, sizeof(*slot), protection, &unused);
    if (!installed) {
        UnmapViewOfFile(bridge);
        CloseHandle(bridge_mapping);
        framework->log_warn("[RE4-DualSense/Mode] WriteFile import changed during setup");
        return false;
    }
    framework->log_info("[RE4-DualSense/Mode] bridge loaded; awaiting supported USB reports");
    return true;
}
