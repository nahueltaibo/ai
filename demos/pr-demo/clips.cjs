// Screenshots the player page make_demo.py wrote for the grocery-savings video,
// so build grocery-savings before this one (build.sh does).
const { join } = require('node:path');
const { pathToFileURL } = require('node:url');
const { existsSync } = require('node:fs');

exports.record = async (context, dir) => {
  const player = join(dir, '..', 'out', 'grocery-savings', 'index.html');
  if (!existsSync(player)) throw new Error('Build grocery-savings first: ' + player + ' is missing');
  const ctx = await context({ viewport: { width: 1280, height: 860 } });
  const page = await ctx.newPage();
  await page.goto(pathToFileURL(player).href);
  await page.evaluate(async () => {
    const v = document.querySelector('video');
    await new Promise(r => v.readyState >= 2 ? r() : v.addEventListener('loadeddata', r, { once: true }));
    v.currentTime = 30;
    await new Promise(r => v.addEventListener('seeked', r, { once: true }));
  });
  await page.screenshot({ path: join(dir, 'slides', 'player.png') });
  await ctx.close();
};
