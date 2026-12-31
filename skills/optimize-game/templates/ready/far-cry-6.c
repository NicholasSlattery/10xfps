/* game: farcry6.exe
 * door: FC_m64d3d12.dll
 * keeps: near
 * recipe: far_cry_6
 * best: thread=1 upload=1 shaders=1
 * part: thread | cpu | nearly all of the gain | the main thread writes its Direct3D calls down, a helper thread makes them, Present included
 * part: upload | cpu | nothing measurable alone, the main thread was the limit | fresh data crosses the bus while the frame before is drawn: 0.2 instead of 2 ms at the start of a frame
 * part: shaders | gpu | about +1% on High, Medium and Low, nothing on Ultra | seven compute shaders that skip work whose result is thrown away: sky and fog, clouds, motion, lighting
 * proof: Ultra with ray tracing 53.4 to 58.4 fps (+9%), High 75.4 to 82.5 (+9%), Medium 88.4 to 98.2 (+11%), Low 97.1 to 107.9 (+11%), turning the camera, 5 runs a side in one start, the same settings on both sides. RTX 4060 laptop, 2560x1600 native, full power
 * proof: that was the version from the lab, with an eighth shader that gave nothing. This build is the same code cleaned up; it passed its self test, and nobody has played with it yet
 * proof: the picture differed from the untouched game's by less than two pictures of the untouched game differ. Not tried: night, rain, the city, a long fight
 * ini: ; Far Cry 6: the same picture with less work. Counts from the next start of the game. 0 = off
 * ini: ; a helper thread makes the Direct3D calls of the main thread
 * ini: thread=0
 * ini: ; fresh data goes to the graphics card one frame earlier (needs thread=1)
 * ini: upload=0
 * ini: ; seven faster shaders, made by `fps install` from your own copy of the game
 * ini: shaders=0
 */
/* No code here: this patch is templates/door, built for this game. */
