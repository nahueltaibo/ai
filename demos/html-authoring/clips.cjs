// Records the html-authoring sample page: open the diagram, zoom in, fit, close.
const { join } = require('node:path');
const { pathToFileURL } = require('node:url');
const { renameSync, mkdirSync } = require('node:fs');

exports.record = async (context, dir) => {
  const out = join(dir, 'slides');
  mkdirSync(out, { recursive: true });
  const size = { width: 1600, height: 900 };
  const url = f => pathToFileURL(join(dir, f)).href;

  // Stills of the page without and with the skill, for the before/after slide.
  const still = await context({ viewport: { width: 900, height: 900 }, deviceScaleFactor: 1 });
  const p = await still.newPage();
  await p.goto(url('before.html'));
  await p.waitForSelector('.diagram svg');
  await p.screenshot({ path: join(out, 'before.png') });
  await p.goto(url('sample.html'));
  await p.waitForSelector('.diagram .expand');
  await p.click('.diagram');
  await p.waitForTimeout(300);
  for (let i = 0; i < 4; i++) { await p.click('[data-zoom="in"]'); await p.waitForTimeout(200); }
  await p.evaluate(() => document.querySelector('.lightbox .stage').scrollBy(150, 0));
  await p.screenshot({ path: join(out, 'after.png') });
  await still.close();

  const ctx = await context({ viewport: size, recordVideo: { dir: out, size } });
  const page = await ctx.newPage();
  await page.goto(url('sample.html'));
  await page.waitForSelector('.diagram .expand');
  const wait = ms => page.waitForTimeout(ms);
  await wait(1500);
  await page.mouse.move(800, 420, { steps: 20 });
  await wait(600);
  await page.click('.diagram');
  await wait(1500);
  for (let i = 0; i < 3; i++) { await page.click('[data-zoom="in"]'); await wait(700); }
  await page.evaluate(() => document.querySelector('.lightbox .stage').scrollBy({ left: 500, top: 150, behavior: 'smooth' }));
  await wait(1800);
  await page.click('[data-zoom="fit"]');
  await wait(1200);
  await page.keyboard.press('Escape');
  await wait(1000);
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.reload();
  await page.waitForSelector('.diagram .expand');
  await wait(2000);
  const video = page.video();
  await ctx.close();
  renameSync(await video.path(), join(out, 'lightbox.webm'));
};
