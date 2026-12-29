/* A tiny Direct3D 11 "game": a cheap and a dear compute step, a full-screen pass, a pass that draws nothing, and a copy. The test for
 * templates/gpu-timer11.c.   gpu11.exe [warp|hw] [frames, 0 = until it is closed] */
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <mmsystem.h>
#include <initguid.h>
#include <d3d11.h>
#include <d3dcompiler.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define OK(x) do { HRESULT hr_ = (x); if (FAILED(hr_)) { printf("line %d: %08lx\n", __LINE__, hr_); return 1; } } while (0)

static const char *HLSL =
    "#ifdef LOOPS\nRWByteAddressBuffer o:register(u0);\n[numthreads(64,1,1)] void main(uint i:SV_DispatchThreadID){\n"
    "uint x=i; for(uint k=0;k<LOOPS;k++) x=x*1664525u+1013904223u; o.Store(i*4,x);}\n#endif\n"
    "#ifdef VERTEX\nfloat4 main(uint i:SV_VertexID):SV_Position{return float4(i==1?3:-1,i==2?-3:1,DEPTH,1);}\n#endif\n"
    "#ifdef PIXEL\nfloat4 main(float4 p:SV_Position):SV_Target{float a=0; for(int k=0;k<PIXEL;k++) a+=sin(p.x*0.01+k)*cos(p.y*0.02+k); return float4(frac(a),p.x/320,p.y/200,1);}\n#endif\n";

static ID3DBlob *compile(const char *name, const char *value, const char *target) {
    D3D_SHADER_MACRO m[] = {{name, value}, {!strcmp(name, "VERTEX") ? "DEPTH" : "UNUSED", value}, {0}}; ID3DBlob *b = NULL, *e = NULL;
    if (FAILED(D3DCompile(HLSL, strlen(HLSL), 0, m, 0, "main", target, 0, 0, &b, &e)) && e) puts((char *)ID3D10Blob_GetBufferPointer(e));
    return b;
}

int main(int argc, char **argv) {
    int warp = argc > 1 && !strcmp(argv[1], "warp"), frames = argc > 2 ? atoi(argv[2]) : 200;
    ID3D11Device *d; ID3D11DeviceContext *c; IDXGISwapChain *sc; ID3D11ComputeShader *cs[2]; ID3D11VertexShader *vs[2]; ID3D11PixelShader *ps[2];
    ID3D11Buffer *buf, *buf2; ID3D11UnorderedAccessView *uav; ID3D11Texture2D *pic, *depth, *back; ID3D11RenderTargetView *rt; ID3D11DepthStencilView *dv; ID3D11DepthStencilState *ds; ID3DBlob *b;
    HWND w = CreateWindowA("STATIC", "gpu11 toy", WS_OVERLAPPEDWINDOW, 0, 0, 340, 240, NULL, NULL, NULL, NULL);
    DXGI_SWAP_CHAIN_DESC sd = {{320, 200, {0, 1}, DXGI_FORMAT_R8G8B8A8_UNORM}, {1, 0}, DXGI_USAGE_RENDER_TARGET_OUTPUT, 1, w, TRUE, DXGI_SWAP_EFFECT_DISCARD, 0};
    timeGetTime(); /* so that winmm.dll is imported */
    ShowWindow(w, SW_SHOWNOACTIVATE);
    OK(D3D11CreateDeviceAndSwapChain(NULL, warp ? D3D_DRIVER_TYPE_WARP : D3D_DRIVER_TYPE_HARDWARE, NULL, D3D11_CREATE_DEVICE_SINGLETHREADED, NULL, 0, D3D11_SDK_VERSION, &sd, &sc, &d, NULL, &c));
    for (int i = 0; i < 2; i++) {
        b = compile("LOOPS", i ? "4000" : "40", "cs_5_0"); OK(ID3D11Device_CreateComputeShader(d, ID3D10Blob_GetBufferPointer(b), ID3D10Blob_GetBufferSize(b), NULL, &cs[i]));
        b = compile("VERTEX", i ? "0.9" : "0.1", "vs_5_0"); OK(ID3D11Device_CreateVertexShader(d, ID3D10Blob_GetBufferPointer(b), ID3D10Blob_GetBufferSize(b), NULL, &vs[i]));
        b = compile("PIXEL", i ? "7" : "20", "ps_5_0"); OK(ID3D11Device_CreatePixelShader(d, ID3D10Blob_GetBufferPointer(b), ID3D10Blob_GetBufferSize(b), NULL, &ps[i]));
    }
    D3D11_BUFFER_DESC bd = {1 << 20, D3D11_USAGE_DEFAULT, D3D11_BIND_UNORDERED_ACCESS, 0, D3D11_RESOURCE_MISC_BUFFER_ALLOW_RAW_VIEWS, 0};
    OK(ID3D11Device_CreateBuffer(d, &bd, NULL, &buf)); OK(ID3D11Device_CreateBuffer(d, &bd, NULL, &buf2));
    D3D11_UNORDERED_ACCESS_VIEW_DESC ud = {DXGI_FORMAT_R32_TYPELESS, D3D11_UAV_DIMENSION_BUFFER}; ud.Buffer.NumElements = 1 << 18; ud.Buffer.Flags = D3D11_BUFFER_UAV_FLAG_RAW;
    OK(ID3D11Device_CreateUnorderedAccessView(d, (ID3D11Resource *)buf, &ud, &uav));
    D3D11_TEXTURE2D_DESC td = {320, 200, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET, 0, 0};
    OK(ID3D11Device_CreateTexture2D(d, &td, NULL, &pic)); OK(ID3D11Device_CreateRenderTargetView(d, (ID3D11Resource *)pic, NULL, &rt));
    td.Format = DXGI_FORMAT_D24_UNORM_S8_UINT; td.BindFlags = D3D11_BIND_DEPTH_STENCIL;
    OK(ID3D11Device_CreateTexture2D(d, &td, NULL, &depth)); OK(ID3D11Device_CreateDepthStencilView(d, (ID3D11Resource *)depth, NULL, &dv));
    D3D11_DEPTH_STENCIL_DESC dd = {TRUE, D3D11_DEPTH_WRITE_MASK_ALL, D3D11_COMPARISON_LESS}; OK(ID3D11Device_CreateDepthStencilState(d, &dd, &ds));
    OK(IDXGISwapChain_GetBuffer(sc, 0, &IID_ID3D11Texture2D, (void **)&back));
    for (int n = 1; !frames || n <= frames; n++) {
        static const float black[4]; D3D11_VIEWPORT v = {0, 0, 320, 200, 0, 1}; ID3D11UnorderedAccessView *none = NULL;
        ID3D11DeviceContext_CSSetUnorderedAccessViews(c, 0, 1, &uav, NULL);
        for (int i = 0; i < 2; i++) { ID3D11DeviceContext_CSSetShader(c, cs[i], NULL, 0); ID3D11DeviceContext_Dispatch(c, 1024, 1, 1); }
        ID3D11DeviceContext_CSSetUnorderedAccessViews(c, 0, 1, &none, NULL);
        ID3D11DeviceContext_CopyResource(c, (ID3D11Resource *)buf2, (ID3D11Resource *)buf);
        ID3D11DeviceContext_ClearRenderTargetView(c, rt, black); ID3D11DeviceContext_ClearDepthStencilView(c, dv, D3D11_CLEAR_DEPTH | D3D11_CLEAR_STENCIL, 1, 0);
        ID3D11DeviceContext_OMSetRenderTargets(c, 1, &rt, dv); ID3D11DeviceContext_OMSetDepthStencilState(c, ds, 0);
        ID3D11DeviceContext_RSSetViewports(c, 1, &v); ID3D11DeviceContext_IASetPrimitiveTopology(c, D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
        for (int i = 0; i < 2; i++) { /* the second one is farther away: every pixel of it fails the depth test */
            ID3D11DeviceContext_VSSetShader(c, vs[i], NULL, 0); ID3D11DeviceContext_PSSetShader(c, ps[i], NULL, 0); ID3D11DeviceContext_Draw(c, 3, 0);
        }
        ID3D11DeviceContext_CopyResource(c, (ID3D11Resource *)back, (ID3D11Resource *)pic);
        OK(IDXGISwapChain_Present(sc, 0, 0));
        for (MSG m; PeekMessageA(&m, NULL, 0, 0, PM_REMOVE);) DispatchMessageA(&m);
        if (frames && n % 20 == 0) Sleep(120);
    }
    puts("done");
    return 0;
}
