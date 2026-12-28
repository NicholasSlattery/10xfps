/* Turns the text of a shader (what `dxc -dumpbin` prints, changed) back into a shader that Direct3D accepts. Uses dxcompiler.dll and dxil.dll of
 * the Windows SDK: dxil-asm <SDK's bin folder> <in.ll> <out.cso>. No graphics card is needed. */
#include <windows.h>
#include <dxcapi.h>
#include <stdio.h>
#include <stdlib.h>

static void check(HRESULT hr, const char *what) { if (FAILED(hr)) { fprintf(stderr, "%s: %08lx\n", what, hr); exit(1); } }
static IDxcBlob *result(IDxcOperationResult *r, const char *what) {
    HRESULT status; IDxcBlobEncoding *errors = NULL; IDxcBlob *b;
    check(r->GetStatus(&status), what);
    if (SUCCEEDED(r->GetErrorBuffer(&errors)) && errors && errors->GetBufferSize()) fwrite(errors->GetBufferPointer(), 1, errors->GetBufferSize(), stderr);
    check(status, what); check(r->GetResult(&b), what);
    return b;
}
static DxcCreateInstanceProc maker(const wchar_t *folder, const wchar_t *dll) {
    wchar_t p[1024]; HMODULE m;
    swprintf_s(p, L"%s\\%s", folder, dll);
    m = LoadLibraryExW(p, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (!m) { fwprintf(stderr, L"%s is missing\n", p); exit(2); }
    return (DxcCreateInstanceProc)GetProcAddress(m, "DxcCreateInstance");
}
int wmain(int argc, wchar_t **args) {
    IDxcUtils *utils; IDxcAssembler *as; IDxcValidator *v; IDxcBlobEncoding *src; IDxcOperationResult *op; FILE *f;
    if (argc != 4) return 1;
    DxcCreateInstanceProc make = maker(args[1], L"dxcompiler.dll"), sign = maker(args[1], L"dxil.dll");
    check(make(CLSID_DxcUtils, IID_PPV_ARGS(&utils)), "tools"); check(make(CLSID_DxcAssembler, IID_PPV_ARGS(&as)), "assembler"); check(sign(CLSID_DxcValidator, IID_PPV_ARGS(&v)), "validator");
    check(utils->LoadFile(args[2], nullptr, &src), "read");
    check(as->AssembleToContainer(src, &op), "assemble");
    IDxcBlob *b = result(op, "assemble");
    check(v->Validate(b, DxcValidatorFlags_InPlaceEdit, &op), "validate");
    result(op, "validate"); /* signed in place */
    if (_wfopen_s(&f, args[3], L"wb")) return 3;
    return fwrite(b->GetBufferPointer(), 1, b->GetBufferSize(), f) != b->GetBufferSize() || fclose(f) ? 4 : 0;
}
