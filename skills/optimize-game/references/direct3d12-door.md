# The door: Direct3D 12 games

`d3d12.dll` and `dxgi.dll` of our own beside the exe. The game gets back wrapped objects with function tables of their own, and every call goes on to Windows. The game's files, its image in memory and Microsoft's shared tables stay untouched. That is why it lives in
Far Cry 6, which closed without a word when the lab's older timer was in it. 64-bit, no anti-cheat. Source: `templates/door`.

```
fps session ready "<game>"            # = door in. Tests itself on a pretend game first
fps session record "<game>"           # the user plays: frame times, prices, processor samples, pictures, saved frames
fps door walls "<game>"               # each step left out in turns, then all of them
fps door steps "<game>"               # the price list of this very place
fps door grab "<game>" [<hash>...]    # save more steps from here
fps search "<game>" [<hash>...]       # game closed. Hundreds of versions of each
fps door set "<game>" thread=1 upload=1
fps door bundle "<game>"              # all winners at once; halves only where they lose
fps door prove "<game>" --name x --scene "<place>"
fps door keep "<game>" --name <fix>   # the build for the user, then door out and apply
```

## Two bold tries that need no code of yours
- **`thread=1`**: the game's main thread only writes its Direct3D calls down, a helper thread makes them, `Present` included. In Far Cry 6 the main thread spent 7.8 of 18.6 ms in there: +10 to +15%, same picture.
- **`upload=1`** (needs the thread): fresh data crosses the bus while the frame before is drawn.
`fps door walls` tells what both give here and now. A game whose processor side is the wall is where they count.

## The search
It reads the shader as text (model 6 only), and tries, one place at a time: work whose result is multiplied by zero or not picked goes behind a branch; short loops written out flat; in `near`, fixed powers as products. Each version runs on every saved frame against the
game's own shader. Wrong values: out. All winners at once, against the best one alone, then halves. The result goes to `use/`, the list of edits to `found/`.

- **`near`** allows one storage step per value and checks 24 runs on their own output, so that an error in a history buffer cannot grow. The picture check stays yours: `fps look`, and your eyes in motion.
- **A thought of your own beats the search.** `fps search "<game>" <hash> --show` writes the text. Ask: what does it work out for every point that is almost always the same, dark, far away or thrown away? Far Cry 6 worked out moonlight all day (-21% of
  that step). Change it, `--text <file>`, and the search goes on from there.
- "The saved frame is not whole" means that something the shader read was not saved. The time still counts, the comparison is against the untouched shader on the same data.
- A read that is not needed is worth more than a hundred sums: most full screen steps wait for the card's memory. The driver flattens loops itself.
- Pixel and vertex shaders are priced and left out, but not saved or searched yet. Those go through `fps lab` where its timer works, or by hand.

## If you change the door
- Windows swaps the function table of a command list at every `Reset`: hand the game an object of your own instead of changing the table.
- A list may only be created or reset on an allocator once the list before it is really closed. If that is still only written down, the driver crashes. This also counts when another thread takes the allocator over and when the helper is switched off.
- `Present` must report at once that the window is covered (`087a0001`). One picture later is a crash at the first Alt+Tab.
- An overlay may be the one that calls `Present` and makes the swap chain. Waiting whenever it takes the swap chain cost 1.8 ms a frame.
- The last bits of a result differ from card to card. A replay runs on the card that the frame came from.
- `fps lab selftest --only door` after every change, about four minutes. Never a real game first.

## For everybody with this game
`templates/ready/<name>.c` with a `door:` line has no code of its own: `fps install` builds the door with that game's faster shaders, made from the user's own copy by a recipe (`scripts/tenx/recipes/far_cry_6.py`) that holds only edits.
