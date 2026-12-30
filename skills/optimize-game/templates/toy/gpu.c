/* A tiny Direct3D 12 "game" with one cheap and one expensive compute step, a clear and a copy: the test for templates/gpu-timer.c.
 * gpu.exe [warp|hw] [frames, 0 = until it is closed] [seconds of silence, then a second swap chain, as after a question at the start]   Looks its functions up the way engines do. */
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <mmsystem.h>
#include <initguid.h>
#include <d3d12.h>
#include <dxgi1_6.h>
#include <d3dcompiler.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define OK(x) do { HRESULT hr_ = (x); if (FAILED(hr_)) { printf("line %d: %08lx\n", __LINE__, hr_); return 1; } } while (0)

static const char *HLSL = "RWByteAddressBuffer o:register(u0);\n[numthreads(64,1,1)] void main(uint i:SV_DispatchThreadID){\n"
                          "uint x=i; for(uint k=0;k<LOOPS;k++) x=x*1664525u+1013904223u; o.Store(i*4,x);}\n";

static ID3DBlob *compile(const char *loops) {
    D3D_SHADER_MACRO m[] = {{"LOOPS", loops}, {0}}; ID3DBlob *b = NULL, *e = NULL;
    if (FAILED(D3DCompile(HLSL, strlen(HLSL), 0, m, 0, "main", "cs_5_0", 0, 0, &b, &e)) && e) puts((char *)ID3D10Blob_GetBufferPointer(e));
    return b;
}

#ifdef TENX_SPLIT
__declspec(dllexport) int render(int argc, char **argv) {
#else
int main(int argc, char **argv) {
#endif
    int warp = argc > 1 && !strcmp(argv[1], "warp"), frames = argc > 2 ? atoi(argv[2]) : 200;
    HMODULE d3d = LoadLibraryA("d3d12.dll"), dxgi = LoadLibraryA("dxgi.dll");
    PFN_D3D12_CREATE_DEVICE make = (PFN_D3D12_CREATE_DEVICE)GetProcAddress(d3d, "D3D12CreateDevice");
    PFN_D3D12_SERIALIZE_ROOT_SIGNATURE ser = (PFN_D3D12_SERIALIZE_ROOT_SIGNATURE)GetProcAddress(d3d, "D3D12SerializeRootSignature");
    HRESULT(WINAPI *mf)(UINT, REFIID, void **) = (void *)GetProcAddress(dxgi, "CreateDXGIFactory2");
#ifdef TENX_SPLIT
    mf = CreateDXGIFactory2;
    make = D3D12CreateDevice;
#endif
    IDXGIFactory4 *f; IDXGIAdapter *ad = NULL; ID3D12Device *d; ID3D12CommandQueue *q; ID3D12CommandAllocator *a; ID3D12GraphicsCommandList *l;
    ID3D12Fence *fence; ID3D12RootSignature *rs; ID3D12PipelineState *pso[2]; ID3D12Resource *buf, *buf2; IDXGISwapChain1 *sc; ID3DBlob *b, *e;
    timeGetTime(); /* so that winmm.dll is imported */
    OK(mf(0, &IID_IDXGIFactory4, (void **)&f));
    if (warp) OK(IDXGIFactory4_EnumWarpAdapter(f, &IID_IDXGIAdapter, (void **)&ad));
    OK(make((IUnknown *)ad, D3D_FEATURE_LEVEL_11_0, &IID_ID3D12Device, (void **)&d)); /* a trial device, as engines do it */
    ID3D12Device_Release(d); FreeLibrary(d3d); /* Direct3D is unloaded, and comes back with fresh function tables */
    printf("Direct3D is %s after the trial\n", GetModuleHandleA("D3D12Core.dll") ? "still loaded" : "unloaded");
    d3d = LoadLibraryA("d3d12.dll");
    make = (PFN_D3D12_CREATE_DEVICE)GetProcAddress(d3d, "D3D12CreateDevice");
#ifdef TENX_SPLIT
    make = D3D12CreateDevice;
#endif
    ser = (PFN_D3D12_SERIALIZE_ROOT_SIGNATURE)GetProcAddress(d3d, "D3D12SerializeRootSignature");
    OK(make((IUnknown *)ad, D3D_FEATURE_LEVEL_11_0, &IID_ID3D12Device, (void **)&d));
    D3D12_COMMAND_QUEUE_DESC qd = {D3D12_COMMAND_LIST_TYPE_DIRECT};
    OK(ID3D12Device_CreateCommandQueue(d, &qd, &IID_ID3D12CommandQueue, (void **)&q));
    OK(ID3D12Device_CreateCommandAllocator(d, qd.Type, &IID_ID3D12CommandAllocator, (void **)&a));
    OK(ID3D12Device_CreateFence(d, 0, 0, &IID_ID3D12Fence, (void **)&fence));
    D3D12_ROOT_PARAMETER rp = {D3D12_ROOT_PARAMETER_TYPE_UAV}; D3D12_ROOT_SIGNATURE_DESC rd = {1, &rp};
    OK(ser(&rd, D3D_ROOT_SIGNATURE_VERSION_1, &b, &e));
    OK(ID3D12Device_CreateRootSignature(d, 0, ID3D10Blob_GetBufferPointer(b), ID3D10Blob_GetBufferSize(b), &IID_ID3D12RootSignature, (void **)&rs));
    for (int i = 0; i < 2; i++) {
        ID3DBlob *cs = compile(i ? "4000" : "40"); D3D12_COMPUTE_PIPELINE_STATE_DESC pd = {rs};
        pd.CS.pShaderBytecode = ID3D10Blob_GetBufferPointer(cs); pd.CS.BytecodeLength = ID3D10Blob_GetBufferSize(cs);
        OK(ID3D12Device_CreateComputePipelineState(d, &pd, &IID_ID3D12PipelineState, (void **)&pso[i]));
    }
    D3D12_HEAP_PROPERTIES hp = {D3D12_HEAP_TYPE_DEFAULT};
    D3D12_RESOURCE_DESC r = {D3D12_RESOURCE_DIMENSION_BUFFER, 0, 1 << 20, 1, 1, 1, 0, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS};
    OK(ID3D12Device_CreateCommittedResource(d, &hp, 0, &r, 0, NULL, &IID_ID3D12Resource, (void **)&buf));
    OK(ID3D12Device_CreateCommittedResource(d, &hp, 0, &r, 0, NULL, &IID_ID3D12Resource, (void **)&buf2));
    HWND w = CreateWindowA("STATIC", "gpu toy", WS_OVERLAPPEDWINDOW, 0, 0, 320, 200, NULL, NULL, NULL, NULL);
    DXGI_SWAP_CHAIN_DESC1 sd = {320, 200, DXGI_FORMAT_R8G8B8A8_UNORM, 0, {1, 0}, DXGI_USAGE_RENDER_TARGET_OUTPUT, 2, 0, DXGI_SWAP_EFFECT_FLIP_DISCARD, 0, DXGI_SWAP_CHAIN_FLAG_ALLOW_TEARING};
    OK(IDXGIFactory4_CreateSwapChainForHwnd(f, (IUnknown *)q, w, &sd, NULL, NULL, &sc));
    if (argc > 3) {
        Sleep(atoi(argv[3]) * 1000);
        w = CreateWindowA("STATIC", "gpu toy 2", WS_OVERLAPPEDWINDOW, 0, 0, 320, 200, NULL, NULL, NULL, NULL);
        OK(IDXGIFactory4_CreateSwapChainForHwnd(f, (IUnknown *)q, w, &sd, NULL, NULL, &sc));
    }
    OK(ID3D12Device_CreateCommandList(d, 0, qd.Type, a, NULL, &IID_ID3D12GraphicsCommandList, (void **)&l));
    for (int n = 1; !frames || n <= frames; n++) {
        ID3D12CommandList *ls[1] = {(ID3D12CommandList *)l};
        D3D12_RESOURCE_BARRIER u = {D3D12_RESOURCE_BARRIER_TYPE_UAV};
        ID3D12GraphicsCommandList_SetComputeRootSignature(l, rs);
        ID3D12GraphicsCommandList_SetComputeRootUnorderedAccessView(l, 0, ID3D12Resource_GetGPUVirtualAddress(buf));
        for (int i = 0; i < 2; i++) {
            ID3D12GraphicsCommandList_SetPipelineState(l, pso[i]);
            ID3D12GraphicsCommandList_Dispatch(l, 1024, 1, 1);
            ID3D12GraphicsCommandList_ResourceBarrier(l, 1, &u);
        }
        ID3D12GraphicsCommandList_CopyBufferRegion(l, buf2, 0, buf, 0, 1 << 20);
        OK(ID3D12GraphicsCommandList_Close(l));
        ID3D12CommandQueue_ExecuteCommandLists(q, 1, ls);
        OK(IDXGISwapChain1_Present(sc, 0, DXGI_PRESENT_ALLOW_TEARING));
        OK(ID3D12CommandQueue_Signal(q, fence, n));
        while (ID3D12Fence_GetCompletedValue(fence) < (UINT64)n) Sleep(0);
        OK(ID3D12CommandAllocator_Reset(a));
        OK(ID3D12GraphicsCommandList_Reset(l, a, NULL));
        if (frames && n % 20 == 0) Sleep(120); /* long enough for a few reports */
    }
    puts("done");
    return 0;
}
