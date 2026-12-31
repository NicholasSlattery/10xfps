// The two steps of door.c. DEAR: 160 reads per point whose sum is multiplied by a mask that is zero for most points. That is the waste `fps search` has to find.
Buffer<float> Fresh : register(t0); Texture2D<float4> In : register(t1); SamplerState S : register(s0);
RWTexture2D<float4> Out : register(u0); RWBuffer<float4> Res : register(u1);
cbuffer A : register(b0) { uint N, W, H, Zero; } cbuffer B : register(b1) { float4 V[4]; }
[numthreads(8, 8, 1)] void main(uint2 p : SV_DispatchThreadID) {
#ifdef DEAR
    float2 uv = (p + 0.5) / float2(W, H); float4 a = In.SampleLevel(S, uv, 0); float mask = saturate(a.w - 0.8) * V[1].x; float3 sum = 0;
    [unroll] for (int i = 0; i < 160; i++) sum += In.SampleLevel(S, uv * (1 + i * V[0].y) + V[2].xy * i, 0).xyz * V[3].z;
    Res[p.y * W + p.x] = float4(a.xyz + sum * mask, Fresh[(p.x + N) % 16384]);
#else
    float v = Fresh[(p.y * W + p.x + N) % 16384]; Out[p] = float4(v, v * V[0].x, frac(v * 7 + p.x * V[2].w), p.x < W / 8 ? 1 : 0.5);
#endif
}
