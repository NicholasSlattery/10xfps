/* Runs a compute shader and its rewrites on what the game gave it in a real frame (saved by door/grab.h), with the game closed: every output bit against the first shader and against
 * what the game itself got, and the card's time, in turns. No game code runs here.
 *   replay12 <grab.bin> <rounds> first.cso second.cso ...
 *   G <words the first shader gets otherwise than the game> <words> <largest difference in storage steps>      0 = the grab is whole
 *   S <number> <ms> <ms, 10%> <ms, 90%> <words that differ from the first> <largest difference in storage steps> <words more than one step off> <the same after 24 runs in a row on its own output> */
#define NOMINMAX
#include <windows.h>
#include <initguid.h>
#include <d3d12.h>
#include <dxgi1_4.h>
#include <stdio.h>
#include <math.h>
#include <algorithm>
#include <string>
#include <vector>
using std::vector; typedef vector<BYTE> Bytes; typedef D3D12_RESOURCE_STATES St;
struct Head { int kind, space, slot, state; UINT64 bytes; UINT xyz[4]; D3D12_RESOURCE_DESC rd; BYTE view[56]; int has_view, plane, raw, pad; }; /* GrabRec of door/grab.h */
struct Thing { Head h; const BYTE *data; ID3D12Resource *r, *up, *back; D3D12_RESOURCE_DESC d; const BYTE *game; };
enum { SRV = 0xC0, UAV = 8, TO = 0x400, FROM = 0x800 };
static ID3D12Device *d; static ID3D12CommandQueue *q; static ID3D12CommandAllocator *al; static ID3D12GraphicsCommandList *l; static ID3D12Fence *f; static UINT64 fv; static HANDLE ev;

static void stop(const char *what, HRESULT h) { fprintf(stderr, "%s: %08lx\n", what, h); exit(2); }
static void ok(HRESULT h, const char *what) { if (FAILED(h)) stop(what, h); }
static void go() {
    ok(l->Close(), "command list"); ID3D12CommandList *x = l; q->ExecuteCommandLists(1, &x); q->Signal(f, ++fv); f->SetEventOnCompletion(fv, ev); WaitForSingleObject(ev, INFINITE);
    ok(d->GetDeviceRemovedReason(), "the card gave up"); al->Reset(); l->Reset(al, NULL);
}
static D3D12_RESOURCE_DESC buffer(UINT64 n, int flags = 0) { return {D3D12_RESOURCE_DIMENSION_BUFFER, 0, n, 1, 1, 1, DXGI_FORMAT_UNKNOWN, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR, (D3D12_RESOURCE_FLAGS)flags}; }
static ID3D12Resource *make(int heap, const D3D12_RESOURCE_DESC &r, int state) { D3D12_HEAP_PROPERTIES h = {(D3D12_HEAP_TYPE)heap}; ID3D12Resource *o = NULL; ok(d->CreateCommittedResource(&h, D3D12_HEAP_FLAG_NONE, &r, (St)state, NULL, IID_PPV_ARGS(&o)), "memory"); return o; }
static ID3D12Resource *filled(const BYTE *p, UINT64 n, UINT64 room) { ID3D12Resource *o = make(2, buffer(std::max(n, room)), D3D12_RESOURCE_STATE_GENERIC_READ); BYTE *m; ok(o->Map(0, NULL, (void **)&m), "map"); memcpy(m, p, (size_t)n); o->Unmap(0, NULL); return o; }
static Bytes file(const char *p) { FILE *x = fopen(p, "rb"); if (!x) stop(p, E_FAIL); _fseeki64(x, 0, SEEK_END); Bytes b((size_t)_ftelli64(x)); rewind(x); if (fread(b.data(), 1, b.size(), x) != b.size()) stop(p, E_FAIL); fclose(x); return b; }
static void turn(ID3D12Resource *r, int a, int b) { D3D12_RESOURCE_BARRIER x = {}; x.Transition = {r, D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES, (St)a, (St)b}; l->ResourceBarrier(1, &x); }

/* a depth texture is filled and read here as the plain numbers it holds */
static int plain(int f) { return f == 19 || f == 20 || f == 21 || f == 39 || f == 40 ? 39 : f == 44 || f == 45 || f == 46 ? 44 : f == 55 ? 53 : f; }
static int seen(int f) { return f == 20 || f == 21 || f == 40 ? 41 : f == 55 ? 56 : f; }
static int half(UINT h) { return h & 0x8000 ? -(int)(h & 0x7fff) : (int)h; }
static int apart(int f, UINT a, UINT b) { /* how many storage steps of this format */
    auto D = [](int x, int y) { return abs(x - y); }; auto parts = [&](int bits) { int m = 0; for (int i = 0; i < 32; i += bits) m = std::max(m, D(a >> i & ((1u << bits) - 1), b >> i & ((1u << bits) - 1))); return m; };
    if (a == b) return 0;
    switch (f) {
    case 9: case 10: case 33: case 34: case 53: case 54: return std::max(D(half(a & 0xffff), half(b & 0xffff)), D(half(a >> 16), half(b >> 16)));
    case 26: return std::max(D(a & 2047, b & 2047), std::max(D(a >> 11 & 2047, b >> 11 & 2047), D(a >> 22, b >> 22)));
    case 23: case 24: case 25: return std::max(D(a & 1023, b & 1023), std::max(D(a >> 10 & 1023, b >> 10 & 1023), std::max(D(a >> 20 & 1023, b >> 20 & 1023), D(a >> 30, b >> 30))));
    case 11: case 13: case 35: case 37: case 56: case 58: return parts(16);
    case 27: case 28: case 29: case 31: case 48: case 49: case 51: case 60: case 61: case 63: case 87: case 91: return parts(8);
    case 2: case 6: case 16: case 41: { float x, y; memcpy(&x, &a, 4); memcpy(&y, &b, 4); double r = fabs((double)x - y) / std::max(1e-30, std::max(fabs((double)x), fabs((double)y))) * 65536; return r == r && r < 1e6 ? (int)ceil(r) : 1000000; } /* one step = 1/65536 of the value */
    }
    return 1000000; /* whole numbers, unknown structures: any difference is too much */
}
static int format_of(const Thing &t) { return t.h.has_view && *(int *)t.h.view ? *(int *)t.h.view : t.d.Dimension == 1 ? 0 : t.d.Format; }

static void copy(Thing &t, ID3D12Resource *b, bool in) {
    if (t.d.Dimension == 1) { in ? l->CopyBufferRegion(t.r, 0, b, 0, t.h.bytes) : l->CopyBufferRegion(b, 0, t.r, 0, t.h.bytes); return; }
    UINT n = t.d.MipLevels * (t.d.Dimension == 4 ? 1 : t.d.DepthOrArraySize); vector<D3D12_PLACED_SUBRESOURCE_FOOTPRINT> at(n); d->GetCopyableFootprints(&t.d, 0, n, 0, at.data(), NULL, NULL, NULL);
    for (UINT i = 0; i < n; i++) {
        D3D12_TEXTURE_COPY_LOCATION x = {t.r, D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX}, y = {b, D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT}; x.SubresourceIndex = i; y.PlacedFootprint = at[i];
        in ? l->CopyTextureRegion(&x, 0, 0, 0, &y, NULL) : l->CopyTextureRegion(&y, 0, 0, 0, &x, NULL);
    }
}
static void view(Thing *t, char kind, D3D12_CPU_DESCRIPTOR_HANDLE c) {
    if (kind == 's') { D3D12_SAMPLER_DESC s = {D3D12_FILTER_MIN_MAG_MIP_LINEAR, D3D12_TEXTURE_ADDRESS_MODE_CLAMP, D3D12_TEXTURE_ADDRESS_MODE_CLAMP, D3D12_TEXTURE_ADDRESS_MODE_CLAMP, 0, 1, D3D12_COMPARISON_FUNC_LESS_EQUAL, {}, 0, 100}; if (t) memcpy(&s, t->h.view, sizeof s); d->CreateSampler(&s, c); return; }
    if (kind == 'b') { D3D12_CONSTANT_BUFFER_VIEW_DESC v = {t ? t->r->GetGPUVirtualAddress() : 0, t ? (UINT)((t->h.bytes + 255) & ~255ull) : 0u}; d->CreateConstantBufferView(&v, c); return; }
    if (kind == 't') {
        D3D12_SHADER_RESOURCE_VIEW_DESC v = {DXGI_FORMAT_R8G8B8A8_UNORM, D3D12_SRV_DIMENSION_TEXTURE2D, D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING}; v.Texture2D.MipLevels = 1; if (!t) { d->CreateShaderResourceView(NULL, &v, c); return; }
        if (!t->h.has_view) { d->CreateShaderResourceView(t->r, NULL, c); return; }
        memcpy(&v, t->h.view, sizeof v); v.Format = (DXGI_FORMAT)seen(v.Format); if (t->d.Dimension == 1) v.Buffer.FirstElement = 0; /* only the seen part was saved */
        if (t->h.plane) { v.Format = DXGI_FORMAT_R8_UINT; v.Texture2D.PlaneSlice = 0; v.Shader4ComponentMapping = D3D12_ENCODE_SHADER_4_COMPONENT_MAPPING(4, 0, 4, 4); }
        d->CreateShaderResourceView(t->r, &v, c); return;
    }
    D3D12_UNORDERED_ACCESS_VIEW_DESC v = {DXGI_FORMAT_R8G8B8A8_UNORM, D3D12_UAV_DIMENSION_TEXTURE2D}; if (!t) { d->CreateUnorderedAccessView(NULL, NULL, &v, c); return; }
    if (!t->h.has_view) { d->CreateUnorderedAccessView(t->r, NULL, NULL, c); return; }
    memcpy(&v, t->h.view, sizeof v); if (t->d.Dimension == 1) v.Buffer.FirstElement = v.Buffer.CounterOffsetInBytes = 0; d->CreateUnorderedAccessView(t->r, NULL, &v, c);
}

int main(int ac, char **av) {
    if (ac < 4) return fprintf(stderr, "replay12 <grab.bin> <rounds> first.cso second.cso ...\n"), 2;
    Bytes all = file(av[1]), layout; int rounds = std::max(1, atoi(av[2])), files = ac - 3; vector<Thing> T, after; vector<std::pair<int, Bytes>> consts; UINT xyz[3] = {}, card[2] = {};
    for (size_t p = 0; p + sizeof(Head) <= all.size();) {
        Thing t = {}; memcpy(&t.h, &all[p], sizeof(Head)); p += sizeof(Head); t.data = all.data() + p; if (t.h.bytes > all.size() - p) stop("the grab is cut off", E_FAIL); p += (size_t)t.h.bytes;
        if (t.h.kind == 'a') memcpy(xyz, t.h.bytes >= 12 ? (const void *)t.data : t.h.xyz, 12), card[0] = t.h.space, card[1] = t.h.slot;
        else if (t.h.kind == 'R') layout.assign(t.data, t.data + t.h.bytes);
        else if (t.h.kind == 'k') consts.push_back({t.h.slot, Bytes(t.data, t.data + t.h.bytes)});
        else if (t.h.kind == 'o') after.push_back(t);
        else if (t.h.bytes || t.h.kind == 's') T.push_back(t);
    }
    IDXGIFactory4 *fa; IDXGIAdapter1 *best = NULL, *a = NULL; SIZE_T most = 0; ok(CreateDXGIFactory1(IID_PPV_ARGS(&fa)), "dxgi");
    for (UINT i = 0; fa->EnumAdapters1(i, &a) == 0; i++) { DXGI_ADAPTER_DESC1 x; a->GetDesc1(&x); if (x.Flags & DXGI_ADAPTER_FLAG_SOFTWARE) continue; if (x.VendorId == card[0] && x.DeviceId == card[1]) { best = a; break; } if (x.DedicatedVideoMemory > most) most = x.DedicatedVideoMemory, best = a; }
    ok(D3D12CreateDevice(best, D3D_FEATURE_LEVEL_12_0, IID_PPV_ARGS(&d)), "device"); D3D12_COMMAND_QUEUE_DESC qd = {}; ok(d->CreateCommandQueue(&qd, IID_PPV_ARGS(&q)), "queue"); ok(d->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(&f)), "fence"); ev = CreateEvent(0, 0, 0, 0);
    ok(d->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&al)), "allocator"); ok(d->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, al, NULL, IID_PPV_ARGS(&l)), "list");

    vector<ID3D12PipelineState *> ps; ID3D12RootSignature *root; vector<Bytes> code; for (int i = 0; i < files; i++) code.push_back(file(av[3 + i])); if (layout.empty()) layout = code[0]; /* some shaders carry it inside */
    ok(d->CreateRootSignature(0, layout.data(), layout.size(), IID_PPV_ARGS(&root)), "layout"); ID3D12VersionedRootSignatureDeserializer *des; ok(D3D12CreateVersionedRootSignatureDeserializer(layout.data(), layout.size(), IID_PPV_ARGS(&des)), "layout");
    const D3D12_VERSIONED_ROOT_SIGNATURE_DESC *vd; ok(des->GetRootSignatureDescAtVersion(D3D_ROOT_SIGNATURE_VERSION_1_0, &vd), "layout"); const D3D12_ROOT_SIGNATURE_DESC &rs = vd->Desc_1_0;
    for (auto &c : code) { D3D12_COMPUTE_PIPELINE_STATE_DESC p = {}; p.pRootSignature = root; p.CS = {c.data(), c.size()}; ID3D12PipelineState *x; ok(d->CreateComputePipelineState(&p, IID_PPV_ARGS(&x)), av[3 + ps.size()]); ps.push_back(x); }

    vector<Thing *> out;
    for (auto &t : T) {
        bool u = t.h.kind == 'u'; if (t.h.kind == 's') continue; if (t.h.kind == 'b') { t.r = filled(t.data, std::min<UINT64>(t.h.bytes, 65536), 65536); continue; }
        t.d = t.h.rd; if (t.h.raw || t.d.Dimension == 1) t.d = buffer((t.h.bytes + 255) & ~255ull, u ? 4 : 0); else { t.d.Alignment = 0; t.d.Layout = D3D12_TEXTURE_LAYOUT_UNKNOWN; t.d.Flags = (D3D12_RESOURCE_FLAGS)(u ? 4 : 0); t.d.Format = t.h.plane ? DXGI_FORMAT_R8_UINT : (DXGI_FORMAT)plain(t.d.Format); }
        t.r = make(1, t.d, D3D12_RESOURCE_STATE_COPY_DEST); t.up = filled(t.data, t.h.bytes, 0); copy(t, t.up, true); turn(t.r, TO, u ? UAV : SRV);
        if (u) { t.back = make(3, buffer(t.h.bytes), TO); for (auto &o : after) if (o.h.slot == t.h.slot && o.h.space == t.h.space && o.h.bytes == t.h.bytes) t.game = o.data; }
    }
    for (auto &t : T) if (t.h.kind == 'u') out.push_back(&t);
    go();

    ID3D12DescriptorHeap *vh, *sh; D3D12_DESCRIPTOR_HEAP_DESC hd = {D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV, 16384, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE}; ok(d->CreateDescriptorHeap(&hd, IID_PPV_ARGS(&vh)), "heap"); hd.Type = D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER; hd.NumDescriptors = 1024; ok(d->CreateDescriptorHeap(&hd, IID_PPV_ARGS(&sh)), "heap");
    UINT vs = d->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV), ss = d->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER), nv = 0, ns = 0; vector<D3D12_GPU_DESCRIPTOR_HANDLE> tab(rs.NumParameters); vector<D3D12_GPU_VIRTUAL_ADDRESS> at(rs.NumParameters);
    auto find = [&](char kind, UINT space, UINT reg) -> Thing * { for (auto &t : T) if (t.h.kind == kind && t.h.space == (int)space && t.h.slot == (int)reg) return &t; return NULL; };
    for (UINT i = 0; i < rs.NumParameters; i++) {
        auto &p = rs.pParameters[i]; if (p.ParameterType == D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS) continue;
        if (p.ParameterType != D3D12_ROOT_PARAMETER_TYPE_DESCRIPTOR_TABLE) { Thing *t = find(p.ParameterType == D3D12_ROOT_PARAMETER_TYPE_CBV ? 'b' : p.ParameterType == D3D12_ROOT_PARAMETER_TYPE_SRV ? 't' : 'u', p.Descriptor.RegisterSpace, p.Descriptor.ShaderRegister); if (t) at[i] = t->r->GetGPUVirtualAddress(); continue; }
        if (!p.DescriptorTable.NumDescriptorRanges) continue; bool sm = p.DescriptorTable.pDescriptorRanges[0].RangeType == D3D12_DESCRIPTOR_RANGE_TYPE_SAMPLER; UINT &from = sm ? ns : nv, next = 0, top = 0, size = sm ? ss : vs;
        tab[i].ptr = (sm ? sh : vh)->GetGPUDescriptorHandleForHeapStart().ptr + (UINT64)from * size;
        for (UINT j = 0; j < p.DescriptorTable.NumDescriptorRanges; j++) {
            auto &g = p.DescriptorTable.pDescriptorRanges[j]; UINT o = g.OffsetInDescriptorsFromTableStart == ~0u ? next : g.OffsetInDescriptorsFromTableStart, n = std::min(g.NumDescriptors, 128u); next = o + n; top = std::max(top, next);
            if (from + top > (sm ? 1024u : 16384u)) stop("too many views", E_FAIL);
            for (UINT k = 0; k < n; k++) { char kind = "tubs"[g.RangeType]; view(find(kind, g.RegisterSpace, g.BaseShaderRegister + k), kind, {(sm ? sh : vh)->GetCPUDescriptorHandleForHeapStart().ptr + (SIZE_T)(from + o + k) * size}); }
        }
        from += top;
    }
    ID3D12QueryHeap *qh; D3D12_QUERY_HEAP_DESC qhd = {D3D12_QUERY_HEAP_TYPE_TIMESTAMP, 2}; ok(d->CreateQueryHeap(&qhd, IID_PPV_ARGS(&qh)), "clock"); ID3D12Resource *stamp = make(3, buffer(16), D3D12_RESOURCE_STATE_COPY_DEST); UINT64 hz; q->GetTimestampFrequency(&hz);
    auto fresh = [&]() { for (auto t : out) { turn(t->r, UAV, TO); copy(*t, t->up, true); turn(t->r, TO, UAV); } };
    auto run = [&](size_t v) {
        ID3D12DescriptorHeap *hs[] = {vh, sh}; l->SetDescriptorHeaps(2, hs); l->SetComputeRootSignature(root); l->SetPipelineState(ps[v]); D3D12_RESOURCE_BARRIER wait = {D3D12_RESOURCE_BARRIER_TYPE_UAV};
        for (UINT i = 0; i < rs.NumParameters; i++) { auto k = rs.pParameters[i].ParameterType; if (tab[i].ptr) l->SetComputeRootDescriptorTable(i, tab[i]); else if (!at[i]) continue; else if (k == D3D12_ROOT_PARAMETER_TYPE_CBV) l->SetComputeRootConstantBufferView(i, at[i]); else if (k == D3D12_ROOT_PARAMETER_TYPE_SRV) l->SetComputeRootShaderResourceView(i, at[i]); else l->SetComputeRootUnorderedAccessView(i, at[i]); }
        for (auto &c : consts) l->SetComputeRoot32BitConstants(c.first, (UINT)c.second.size() / 4, c.second.data(), 0);
        l->EndQuery(qh, D3D12_QUERY_TYPE_TIMESTAMP, 0); l->Dispatch(xyz[0], xyz[1], xyz[2]); l->ResourceBarrier(1, &wait); l->EndQuery(qh, D3D12_QUERY_TYPE_TIMESTAMP, 1); l->ResolveQueryData(qh, D3D12_QUERY_TYPE_TIMESTAMP, 0, 2, stamp, 0);
    };
    auto result = [&](size_t v, int times) { vector<Bytes> r; fresh(); for (int i = 0; i < times; i++) run(v); for (auto t : out) { turn(t->r, UAV, FROM); copy(*t, t->back, false); turn(t->r, FROM, UAV); } go(); for (auto t : out) { BYTE *p; ok(t->back->Map(0, NULL, (void **)&p), "map"); r.push_back(Bytes(p, p + t->h.bytes)); t->back->Unmap(0, NULL); } return r; };
    struct Off { UINT64 words, differ, more; int most; };
    auto compare = [&](const vector<Bytes> &a, const vector<Bytes> &b) { Off o = {}; for (size_t i = 0; i < out.size(); i++) { int f_ = format_of(*out[i]); const UINT *x = (const UINT *)a[i].data(), *y = (const UINT *)b[i].data(); for (size_t k = 0; k < a[i].size() / 4; k++) { o.words++; if (x[k] == y[k]) continue; int s = apart(f_, x[k], y[k]); o.differ++; o.more += s > 1; o.most = std::max(o.most, s); } } return o; };
    vector<Bytes> first = result(0, 1), long_first = result(0, 24), game; bool whole = !out.empty(); for (size_t i = 0; i < out.size(); i++) { game.push_back(out[i]->game ? Bytes(out[i]->game, out[i]->game + out[i]->h.bytes) : first[i]); whole = whole && out[i]->game; }
    { Off o = compare(game, first); printf("G %llu %llu %d\n", whole ? o.differ : o.words, o.words, whole ? o.most : 1000000); }
    vector<Off> off, late; for (size_t v = 0; v < ps.size(); v++) { off.push_back(compare(first, result(v, 1))); late.push_back(compare(long_first, result(v, 24))); }
    vector<vector<double>> ms(ps.size());
    for (int k = 0; k < rounds; k++) for (size_t i = 0; i < ps.size(); i++) { size_t v = (i + k) % ps.size(); for (int warm = 0; warm < 2; warm++) { fresh(); run(v); go(); } UINT64 *t; ok(stamp->Map(0, NULL, (void **)&t), "map"); ms[v].push_back((t[1] - t[0]) * 1e3 / hz); stamp->Unmap(0, NULL); }
    for (size_t v = 0; v < ps.size(); v++) { auto &s = ms[v]; std::sort(s.begin(), s.end()); printf("S %zu %.5f %.5f %.5f %llu %d %llu %llu\n", v, s[s.size() / 2], s[s.size() / 10], s[s.size() * 9 / 10], off[v].differ, off[v].most, off[v].more, late[v].more); }
    return 0;
}
