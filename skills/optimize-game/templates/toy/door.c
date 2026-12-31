/* A small Direct3D 12 "game" for templates/door: three command lists in turns, fresh data every frame through an upload heap, tables, constants and an address in the layout, a texture, a sampler,
 * and one dear compute step whose work is mostly multiplied by zero. The card's results are added up over all frames and printed: one wrong bit anywhere changes the number.
 * door.exe <frames, 0 = until it is closed>, with cheap.cso and dear.cso (door.hlsl) next to it. */
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <initguid.h>
#include <d3d12.h>
#include <dxgi1_6.h>
#include <stdio.h>
#include <stdlib.h>
#define OK(x) do { HRESULT hr_ = (x); if (FAILED(hr_)) { printf("line %d: %08lx\n", __LINE__, hr_); return 1; } } while (0)
enum { W = 512, H = 512, LATE = 3, FRESH = 64 << 10, OUT_ = W * H * 16 };
static ID3D12Device *d;
static ID3D12Resource *buffer(int heap, UINT64 n, int flags, int state) {
    D3D12_HEAP_PROPERTIES hp = {heap}; D3D12_RESOURCE_DESC r = {D3D12_RESOURCE_DIMENSION_BUFFER, 0, n, 1, 1, 1, 0, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR, flags}; ID3D12Resource *o = NULL;
    ID3D12Device_CreateCommittedResource(d, &hp, 0, &r, state, NULL, &IID_ID3D12Resource, (void **)&o); return o;
}
static ID3D12PipelineState *pipeline(ID3D12RootSignature *rs, const char *file) {
    static BYTE code[1 << 20]; D3D12_COMPUTE_PIPELINE_STATE_DESC p = {rs}; ID3D12PipelineState *o = NULL; FILE *f = fopen(file, "rb"); if (!f) return NULL;
    p.CS.BytecodeLength = fread(code, 1, sizeof code, f); p.CS.pShaderBytecode = code; fclose(f); ID3D12Device_CreateComputePipelineState(d, &p, &IID_ID3D12PipelineState, (void **)&o); return o;
}
static void turn(ID3D12GraphicsCommandList *l, ID3D12Resource *r, int a, int b) { D3D12_RESOURCE_BARRIER x = {0}; x.Transition.pResource = r; x.Transition.Subresource = ~0u; x.Transition.StateBefore = a; x.Transition.StateAfter = b; ID3D12GraphicsCommandList_ResourceBarrier(l, 1, &x); }

int main(int argc, char **argv) {
    int frames = argc > 1 ? atoi(argv[1]) : 300; IDXGIFactory4 *f; ID3D12CommandQueue *q; ID3D12CommandAllocator *a[LATE]; ID3D12GraphicsCommandList *l[LATE]; ID3D12Fence *fence; ID3D12RootSignature *rs; ID3D12PipelineState *cheap, *dear;
    IDXGISwapChain1 *sc; IDXGIAdapter1 *card = NULL; ID3DBlob *b, *e; ID3D12DescriptorHeap *seen, *hidden, *samplers; ID3D12Resource *up[LATE], *fresh, *tex, *res, *back[LATE]; BYTE *pu[LATE]; UINT *pb[LATE]; UINT64 sum = 14695981039346656037ull; HANDLE ev = CreateEvent(NULL, 0, 0, NULL);
    OK(CreateDXGIFactory2(0, &IID_IDXGIFactory4, (void **)&f)); { IDXGIFactory6 *f6; if (SUCCEEDED(IDXGIFactory4_QueryInterface(f, &IID_IDXGIFactory6, (void **)&f6))) IDXGIFactory6_EnumAdapterByGpuPreference(f6, 0, DXGI_GPU_PREFERENCE_HIGH_PERFORMANCE, &IID_IDXGIAdapter1, (void **)&card); } OK(D3D12CreateDevice((IUnknown *)card, D3D_FEATURE_LEVEL_12_0, &IID_ID3D12Device, (void **)&d));
    D3D12_COMMAND_QUEUE_DESC qd = {D3D12_COMMAND_LIST_TYPE_DIRECT}; OK(ID3D12Device_CreateCommandQueue(d, &qd, &IID_ID3D12CommandQueue, (void **)&q)); OK(ID3D12Device_CreateFence(d, 0, 0, &IID_ID3D12Fence, (void **)&fence));
    D3D12_DESCRIPTOR_RANGE g[3] = {{D3D12_DESCRIPTOR_RANGE_TYPE_SRV, 2, 0, 0, ~0u}, {D3D12_DESCRIPTOR_RANGE_TYPE_UAV, 2, 0, 0, ~0u}, {D3D12_DESCRIPTOR_RANGE_TYPE_SAMPLER, 1, 0, 0, ~0u}}; D3D12_ROOT_PARAMETER rp[4] = {0};
    rp[0].DescriptorTable.NumDescriptorRanges = 2; rp[0].DescriptorTable.pDescriptorRanges = g; rp[1].DescriptorTable.NumDescriptorRanges = 1; rp[1].DescriptorTable.pDescriptorRanges = g + 2;
    rp[2].ParameterType = D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS; rp[2].Constants.Num32BitValues = 4; rp[3].ParameterType = D3D12_ROOT_PARAMETER_TYPE_CBV; rp[3].Descriptor.ShaderRegister = 1;
    D3D12_ROOT_SIGNATURE_DESC rd = {4, rp}; OK(D3D12SerializeRootSignature(&rd, D3D_ROOT_SIGNATURE_VERSION_1, &b, &e)); OK(ID3D12Device_CreateRootSignature(d, 0, ID3D10Blob_GetBufferPointer(b), ID3D10Blob_GetBufferSize(b), &IID_ID3D12RootSignature, (void **)&rs));
    if (!(cheap = pipeline(rs, "cheap.cso")) || !(dear = pipeline(rs, "dear.cso"))) return puts("no shaders"), 1;
    fresh = buffer(1, FRESH, 0, D3D12_RESOURCE_STATE_COPY_DEST); res = buffer(1, OUT_, 4, D3D12_RESOURCE_STATE_UNORDERED_ACCESS);
    D3D12_HEAP_PROPERTIES hp = {D3D12_HEAP_TYPE_DEFAULT}; D3D12_RESOURCE_DESC td = {D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, W, H, 1, 1, DXGI_FORMAT_R16G16B16A16_FLOAT, {1, 0}, 0, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS}; OK(ID3D12Device_CreateCommittedResource(d, &hp, 0, &td, D3D12_RESOURCE_STATE_UNORDERED_ACCESS, NULL, &IID_ID3D12Resource, (void **)&tex));
    for (int i = 0; i < LATE; i++) {
        up[i] = buffer(2, FRESH + 256, 0, D3D12_RESOURCE_STATE_GENERIC_READ); back[i] = buffer(3, OUT_, 0, D3D12_RESOURCE_STATE_COPY_DEST); OK(ID3D12Resource_Map(up[i], 0, NULL, (void **)&pu[i])); OK(ID3D12Resource_Map(back[i], 0, NULL, (void **)&pb[i]));
        OK(ID3D12Device_CreateCommandAllocator(d, 0, &IID_ID3D12CommandAllocator, (void **)&a[i])); OK(ID3D12Device_CreateCommandList(d, 0, 0, a[i], NULL, &IID_ID3D12GraphicsCommandList, (void **)&l[i])); OK(ID3D12GraphicsCommandList_Close(l[i]));
    }
    /* as engines do it: views are made in a hidden heap and copied into the one the card sees */
    D3D12_DESCRIPTOR_HEAP_DESC hd = {D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV, 64, 0}; OK(ID3D12Device_CreateDescriptorHeap(d, &hd, &IID_ID3D12DescriptorHeap, (void **)&hidden)); hd.Flags = 1; OK(ID3D12Device_CreateDescriptorHeap(d, &hd, &IID_ID3D12DescriptorHeap, (void **)&seen));
    hd.Type = D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER; hd.NumDescriptors = 8; OK(ID3D12Device_CreateDescriptorHeap(d, &hd, &IID_ID3D12DescriptorHeap, (void **)&samplers));
    D3D12_CPU_DESCRIPTOR_HANDLE ch, cs, cm; D3D12_GPU_DESCRIPTOR_HANDLE gs, gm; ((void (STDMETHODCALLTYPE *)(void *, void *))hidden->lpVtbl->GetCPUDescriptorHandleForHeapStart)(hidden, &ch); ((void (STDMETHODCALLTYPE *)(void *, void *))seen->lpVtbl->GetCPUDescriptorHandleForHeapStart)(seen, &cs);
    ((void (STDMETHODCALLTYPE *)(void *, void *))samplers->lpVtbl->GetCPUDescriptorHandleForHeapStart)(samplers, &cm); ((void (STDMETHODCALLTYPE *)(void *, void *))seen->lpVtbl->GetGPUDescriptorHandleForHeapStart)(seen, &gs); ((void (STDMETHODCALLTYPE *)(void *, void *))samplers->lpVtbl->GetGPUDescriptorHandleForHeapStart)(samplers, &gm);
    UINT st = ID3D12Device_GetDescriptorHandleIncrementSize(d, 0); D3D12_SHADER_RESOURCE_VIEW_DESC sv = {DXGI_FORMAT_R32_FLOAT, D3D12_SRV_DIMENSION_BUFFER, D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING}; sv.Buffer.NumElements = FRESH / 4; D3D12_UNORDERED_ACCESS_VIEW_DESC uv = {DXGI_FORMAT_R32G32B32A32_FLOAT, D3D12_UAV_DIMENSION_BUFFER}; uv.Buffer.NumElements = W * H;
    D3D12_SHADER_RESOURCE_VIEW_DESC none = {DXGI_FORMAT_R16G16B16A16_FLOAT, D3D12_SRV_DIMENSION_TEXTURE2D, D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING}; none.Texture2D.MipLevels = 1; D3D12_UNORDERED_ACCESS_VIEW_DESC nout = {DXGI_FORMAT_R16G16B16A16_FLOAT, D3D12_UAV_DIMENSION_TEXTURE2D};
    D3D12_CPU_DESCRIPTOR_HANDLE at[4], cs4 = {cs.ptr + (SIZE_T)st * 4}; D3D12_GPU_DESCRIPTOR_HANDLE gs4 = {gs.ptr + (UINT64)st * 4}; for (int i = 0; i < 4; i++) at[i].ptr = ch.ptr + (SIZE_T)st * (8 + i);
    ID3D12Device_CreateShaderResourceView(d, fresh, &sv, at[0]); ID3D12Device_CreateShaderResourceView(d, NULL, &none, at[1]); ID3D12Device_CreateUnorderedAccessView(d, tex, NULL, NULL, at[2]); ID3D12Device_CreateUnorderedAccessView(d, res, NULL, &uv, at[3]);
    ID3D12Device_CopyDescriptorsSimple(d, 4, cs, at[0], 0); ID3D12Device_CreateShaderResourceView(d, tex, NULL, at[1]); ID3D12Device_CreateUnorderedAccessView(d, NULL, NULL, &nout, at[2]); ID3D12Device_CopyDescriptorsSimple(d, 4, cs4, at[0], 0);
    D3D12_SAMPLER_DESC sm = {D3D12_FILTER_MIN_MAG_MIP_LINEAR, 1, 3, 1, 0, 1}; sm.MaxLOD = 100; ID3D12Device_CreateSampler(d, &sm, cm);
    HWND w = CreateWindowA("STATIC", "door toy", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 0, 0, 320, 200, NULL, NULL, NULL, NULL); DXGI_SWAP_CHAIN_DESC1 sd = {320, 200, DXGI_FORMAT_R8G8B8A8_UNORM, 0, {1, 0}, DXGI_USAGE_RENDER_TARGET_OUTPUT, 3, 0, DXGI_SWAP_EFFECT_FLIP_DISCARD, 0, DXGI_SWAP_CHAIN_FLAG_ALLOW_TEARING};
    OK(IDXGIFactory4_CreateSwapChainForHwnd(f, (IUnknown *)q, w, &sd, NULL, NULL, &sc));
    for (int n = 1; !frames || n <= frames + LATE; n++) {
        int k = n % LATE; float *p = (float *)(pu[k] + 256); MSG m; ID3D12CommandList *x[1] = {(ID3D12CommandList *)l[k]}; UINT c4[4] = {n % 50, W, H, 0}; ID3D12DescriptorHeap *hs[2] = {seen, samplers}; float *cb = (float *)pu[k];
        while (PeekMessage(&m, NULL, 0, 0, PM_REMOVE)) DispatchMessage(&m);
        if (n > LATE && ID3D12Fence_GetCompletedValue(fence) < (UINT64)(n - LATE)) { ID3D12Fence_SetEventOnCompletion(fence, n - LATE, ev); WaitForSingleObject(ev, INFINITE); }
        if (n > LATE && frames) for (UINT i = 0; i < OUT_ / 4; i += 61) sum = (sum ^ pb[k][i]) * 1099511628211ull;
        for (int i = 0; i < FRESH / 4; i++) p[i] = (float)((i * 7 + n % 50 * 13) % 101) / 101; for (int i = 0; i < 16; i++) cb[i] = 1.0f / (i + 1 + n % 7);
        OK(ID3D12CommandAllocator_Reset(a[k])); OK(ID3D12GraphicsCommandList_Reset(l[k], a[k], cheap)); ID3D12GraphicsCommandList_SetDescriptorHeaps(l[k], 2, hs);
        ID3D12GraphicsCommandList_CopyBufferRegion(l[k], fresh, 0, up[k], 256, FRESH); turn(l[k], fresh, 0x400, 0x40);
        ID3D12GraphicsCommandList_SetComputeRootSignature(l[k], rs); ID3D12GraphicsCommandList_SetComputeRootDescriptorTable(l[k], 0, gs); ID3D12GraphicsCommandList_SetComputeRootDescriptorTable(l[k], 1, gm); ID3D12GraphicsCommandList_SetComputeRoot32BitConstants(l[k], 2, 4, c4, 0); ID3D12GraphicsCommandList_SetComputeRootConstantBufferView(l[k], 3, ID3D12Resource_GetGPUVirtualAddress(up[k]));
        ID3D12GraphicsCommandList_Dispatch(l[k], W / 8, H / 8, 1); turn(l[k], tex, 8, 0x40);
        ID3D12GraphicsCommandList_SetPipelineState(l[k], dear); ID3D12GraphicsCommandList_SetComputeRootDescriptorTable(l[k], 0, gs4); ID3D12GraphicsCommandList_Dispatch(l[k], W / 8, H / 8, 1);
        turn(l[k], tex, 0x40, 8); turn(l[k], fresh, 0x40, 0x400); turn(l[k], res, 8, 0x800); ID3D12GraphicsCommandList_CopyBufferRegion(l[k], back[k], 0, res, 0, OUT_); turn(l[k], res, 0x800, 8);
        OK(ID3D12GraphicsCommandList_Close(l[k])); ID3D12CommandQueue_ExecuteCommandLists(q, 1, x); { HRESULT r = IDXGISwapChain1_Present(sc, 0, DXGI_PRESENT_ALLOW_TEARING); if (FAILED(r)) OK(r); } OK(ID3D12CommandQueue_Signal(q, fence, n));
    }
    printf("sum %016llx\n", sum); return 0;
}
