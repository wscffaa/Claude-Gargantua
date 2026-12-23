// Windows 10+; build from source with MinGW-w64. See README.md.
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <fwpmu.h>
#include <stdio.h>
#include <wchar.h>

// Windows SDK fwpmu.h identifiers missing from some MinGW-w64 headers.
static const GUID connect4 = {0xc38d57d1,0x05a7,0x4c33,{0x90,0x4f,0x7f,0xbc,0xee,0xe6,0x0e,0x82}};
static const GUID connect6 = {0x4a72393b,0x319f,0x44bc,{0x84,0xc3,0xba,0x54,0xdc,0xb3,0xb6,0xb4}};
static const GUID universal = {0xeebecc03,0xced4,0x4380,{0x81,0x9a,0x27,0x34,0x39,0x7b,0x2b,0x74}};
static const GUID appId = {0xd78e1e87,0x8644,0x4ea5,{0x94,0x37,0xd8,0x09,0xec,0xef,0xc9,0x71}};
static const GUID address = {0xb235ae9a,0x1d64,0x49b8,{0xa4,0x4c,0x5f,0xf3,0xd9,0x09,0x50,0x45}};
static const GUID port = {0xc35a604d,0xd22b,0x4e1a,{0x91,0xb4,0x68,0xf6,0x74,0xee,0x67,0x4b}};
static const GUID protocol = {0x3971ef2b,0x623e,0x4f9a,{0x8c,0xb1,0x6e,0x79,0xb8,0x06,0xb9,0xa7}};

// A fixed namespace permits removal even after npm deletes an executable.
static const GUID baseKey = {0x01ddd978,0x728d,0x4c59,{0xb7,0xdf,0x1b,0xa8,0x29,0xc1,0x22,0}};
static wchar_t label[] = L"Claude-Gargantua Windows CLI example";
enum { MAX_PATHS = 4, RULES_PER_PATH = 4, PERSISTENT = 1, DISABLED = 0x20 };
enum Mode { CHECK, INSTALL, REMOVE };

// The engine can reorder conditions. Match each expected field by key and type.
static BOOL contains(const FWPM_FILTER0 *existing, const FWPM_FILTER_CONDITION0 *want) {
    for (UINT32 i = 0; i < existing->numFilterConditions; i++) {
        const FWPM_FILTER_CONDITION0 *c = &existing->filterCondition[i];
        if (!IsEqualGUID(&c->fieldKey, &want->fieldKey)) continue;
        const FWP_CONDITION_VALUE0 *a = &c->conditionValue, *b = &want->conditionValue;
        if (c->matchType != want->matchType || a->type != b->type) return FALSE;
        switch (a->type) {
            case FWP_UINT8:  return a->uint8 == b->uint8;
            case FWP_UINT16: return a->uint16 == b->uint16;
            case FWP_UINT32: return a->uint32 == b->uint32;
            case FWP_BYTE_BLOB_TYPE:
                return a->byteBlob && a->byteBlob->size == b->byteBlob->size &&
                    !memcmp(a->byteBlob->data, b->byteBlob->data, b->byteBlob->size);
            default: return FALSE;
        }
    }
    return FALSE;
}

static DWORD rule(HANDLE engine, enum Mode mode, unsigned slot, FWP_BYTE_BLOB *app) {
    FWPM_FILTER0 f = {0}, *old = NULL;
    f.filterKey = baseKey;
    f.filterKey.Data4[7] = (BYTE)slot;
    DWORD result = FwpmFilterGetByKey0(engine, &f.filterKey, &old);
    if (result && result != (DWORD)FWP_E_FILTER_NOT_FOUND) return result;
    if (old && (!old->displayData.name || wcscmp(old->displayData.name, label))) {
        FwpmFreeMemory0((void **)&old);
        return ERROR_ALREADY_EXISTS;
    }
    if (mode == REMOVE) {
        if (!old) return ERROR_SUCCESS;
        FwpmFreeMemory0((void **)&old);
        return FwpmFilterDeleteByKey0(engine, &f.filterKey);
    }
    if (!old && mode == CHECK) return (DWORD)FWP_E_FILTER_NOT_FOUND;

    // Block the complement of TCP 127.0.0.1:17896. No allow rule overrides other policies.
    FWPM_FILTER_CONDITION0 c[2] = {0};
    c[0].fieldKey = appId;
    c[0].matchType = FWP_MATCH_EQUAL;
    c[0].conditionValue.type = FWP_BYTE_BLOB_TYPE;
    c[0].conditionValue.byteBlob = app;
    c[1].matchType = FWP_MATCH_NOT_EQUAL;
    f.layerKey = connect4;
    f.numFilterConditions = 2;
    switch (slot % RULES_PER_PATH) {
        case 0:
            c[1].fieldKey = address;
            c[1].conditionValue.type = FWP_UINT32;
            c[1].conditionValue.uint32 = 0x7f000001; // WFP IPv4 values use host byte order.
            break;
        case 1:
            c[1].fieldKey = port;
            c[1].conditionValue.type = FWP_UINT16;
            c[1].conditionValue.uint16 = 17896;
            break;
        case 2:
            c[1].fieldKey = protocol;
            c[1].conditionValue.type = FWP_UINT8;
            c[1].conditionValue.uint8 = 6;
            break;
        case 3:
            f.layerKey = connect6;
            f.numFilterConditions = 1;
            break;
    }
    f.subLayerKey = universal;
    f.displayData.name = label;
    f.flags = PERSISTENT;
    f.action.type = FWP_ACTION_BLOCK;
    f.filterCondition = c;
    if (!old) return FwpmFilterAdd0(engine, &f, NULL, NULL);

    // Never retarget a rule that may be protecting another installation.
    BOOL same = (old->flags & PERSISTENT) && !(old->flags & DISABLED) &&
        old->action.type == FWP_ACTION_BLOCK && IsEqualGUID(&old->layerKey, &f.layerKey) &&
        IsEqualGUID(&old->subLayerKey, &universal) && old->numFilterConditions == f.numFilterConditions;
    for (UINT32 i = 0; same && i < f.numFilterConditions; i++) same = contains(old, &c[i]);
    FwpmFreeMemory0((void **)&old);
    return same ? ERROR_SUCCESS : ERROR_INVALID_DATA;
}

int wmain(int argc, wchar_t **argv) {
    enum Mode mode;
    if (argc == 2 && !wcscmp(argv[1], L"remove")) mode = REMOVE;
    else if (argc >= 3 && argc <= MAX_PATHS + 2 && !wcscmp(argv[1], L"check")) mode = CHECK;
    else if (argc >= 3 && argc <= MAX_PATHS + 2 && !wcscmp(argv[1], L"install")) mode = INSTALL;
    else {
        fputs("Usage: guard (install|check) <full path to claude.exe> [aliases...] or guard remove\n", stderr);
        return 2;
    }
    HANDLE engine = NULL;
    DWORD result = FwpmEngineOpen0(NULL, RPC_C_AUTHN_WINNT, NULL, NULL, &engine);
    if (!result) result = FwpmTransactionBegin0(engine, mode == CHECK ? 1 : 0);
    BOOL transaction = !result;
    int paths = mode == REMOVE ? MAX_PATHS : argc - 2;
    for (int i = 0; !result && i < paths; i++) {
        FWP_BYTE_BLOB *app = NULL;
        if (mode != REMOVE) {
            const wchar_t *path = argv[i + 2], *file = wcsrchr(path, L'\\');
            if (!file || _wcsicmp(file + 1, L"claude.exe") || wcslen(path) < 4 ||
                path[1] != L':' || path[2] != L'\\') {
                result = ERROR_INVALID_NAME;
                break;
            }
            result = FwpmGetAppIdFromFileName0(path, &app);
        }
        for (int k = 0; !result && k < RULES_PER_PATH; k++)
            result = rule(engine, mode, RULES_PER_PATH * i + k, app);
        if (app) FwpmFreeMemory0((void **)&app);
    }
    if (!result) result = FwpmTransactionCommit0(engine);
    if (result && transaction) FwpmTransactionAbort0(engine);
    if (engine) FwpmEngineClose0(engine);
    if (result) fprintf(stderr, "WFP operation failed (0x%08lx).\n", (unsigned long)result);
    return result ? 1 : 0;
}
