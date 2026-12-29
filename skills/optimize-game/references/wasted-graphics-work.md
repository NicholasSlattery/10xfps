# Wasted graphics work: a checklist

What to look for in the shaders and passes a price list names. Most of it keeps the picture exactly the same, so it comes before any trade.

**Where the numbers come from:** one session with Alien: Isolation (Direct3D 11, 32-bit, RTX 4060 laptop, 2560x1600, highest settings), flipped on and off inside one run. Unless a line says "3 runs a side", it was
seen in single runs: explored, not proven. Your game has other numbers. The list tells you where to look, not what you will get.

All of it together, 3 runs a side in the game's own benchmark: 148.5 -> 213.3 fps (+44%), at the same watts (106.5 and 107.1 W for card and processor), so 642 -> 464 millijoules a frame. **In real play it was +10 to +29%**, depending on the view: that benchmark runs effects the game's own menu does not offer (`own-benchmark.md`). No single item gave that. **One broken
thing is not always one place**: here it was the same careless habit in 80 shaders. Find a habit once, then search for it everywhere: `fps shader show` on each full-screen effect and each light.

| Look for | How it shows | Cure | Saved per frame there |
|---|---|---|---|
| **The same samples read twice.** A filter first counts blockers, then blurs, over the very same points | two loops, or two long rows of `sample_c`/`gather4_c`, with the same offsets | read once, keep the values, use them for both | up to 2.2 ms, over all shadowed lights |
| **Too many values held at once.** An unrolled loop makes the compiler keep everything until the end | `dcl_temps` far above 30. The filter above held 112, a tight loop 12 | write it as a loop with a small table. The card runs more pixels at a time | part of the line above |
| **No early way out.** Pixels outside the light, behind it, fully in shadow or in the sky still pay for everything | no `discard`, `ret` or branch near the top; the cheap factors are multiplied in last | work out the cheap factors first (distance, cone, direction). Is one 0? Leave | 0.5 to 0.7 ms |
| **Blurs at full size for something soft** | occlusion, fog or glow blurred at the screen's size, though it was made at half | blur at the size it was made at, scale up once, watch the edges. Not exact: visual | 0.5 to 0.7 ms |
| **Copies nobody reads** | `CopyResource` or a full-screen draw whose target is never read before it is written again | leave it out while nobody reads it. Another view, a menu or a scope may need it | 0.2 to 0.4 ms |
| **Colour worked out and thrown away** | the colour write mask is 0, but the pixel shader is the full one. Common in depth and stencil passes | a shader without the colour part. Keep `discard` and depth output, they still count | up to 0.4 ms |
| **Passes that could be one** | several full-screen steps in a row, each reading only its own pixel of the one before | one shader that does all of them. A pass that reads neighbours ends the chain | 0.1 to 0.2 ms each |
| **More precision or channels than the reader uses** | a target of 16 bits a channel that ends in an 8-bit one | the smaller format. Check for bands in dark places | not tried there |
| **Full-screen triangles drawn as two** | 6 vertices for a full-screen effect | one large triangle | not tried there |

What gave nothing there, so do not start with it: copying a target only on demand, starting threads without a barrier, a flag for the driver's own threads, moving threads to efficiency cores, a more exact timer.

**The benchmark was kinder than the game.** In real play the finished patch gave +10 to +29%, depending on the view, and +14% on a walk: fewer shadowed lights in view, and settings from the menu, not forced ones. Measure both, and say the smaller one first.

## In which order

1. `fps price "<game>" --gpu --detail`. Full-screen effects all draw into pictures of one size; without `--detail` they are one line.
2. For each dear shader, `fps lab try --free --skip <hash>`: what is it worth at most?
3. `fps shader show`: go down the table above. Write yours in HLSL with the same registers, `fps shader build`.
4. **Is it the same?** Direct3D 11: `fps lab same "<game>" --shader <hash>`. The rest: `references/exact-rewrites.md`.
5. Up to five of them at once: `fps lab ride` while the benchmark or a ride goes on.
6. The winners together as one idea in a last ride, then `fps lab prove`.

## Traps

- **"No difference" may mean that nothing was drawn.** It happened there several times: the step was not visible at that spot, so every version passed. `lab same` says `NOTHING DRAWN` in that case.
- **Order of arithmetic.** `a*b*c` and `a*(b*c)` differ in the last bit. For byte-for-byte the same, keep the order, and `precise` where the compiler would change it.
- **`sample` inside a branch** needs the slope of the neighbouring pixels. Use `sample_l` or `sample_d`, or take the sample before the branch.
- **Direct3D 11 step times have holes**: the card waits for the processor in between, and the step before the hole looks dearer than it is. Leave it out to learn its worth.
- **Gains do not add up.** Two cures for one step share its milliseconds.
