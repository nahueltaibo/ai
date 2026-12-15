// Renders each demo's slides.html to PNGs (one per <section class="slide">)
// and runs its clips.cjs, if any, to record browser clips.
//   node demos/build.cjs [skill ...]
const { chromium } = require('playwright');
const { readdirSync, existsSync, mkdirSync } = require('node:fs');
const { join } = require('node:path');
const { pathToFileURL } = require('node:url');

const here = __dirname;
const wanted = process.argv.slice(2);
const skills = readdirSync(here, { withFileTypes: true })
  .filter(d => d.isDirectory() && existsSync(join(here, d.name, 'slides.html')))
  .map(d => d.name)
  .filter(n => !wanted.length || wanted.includes(n));

(async () => {
const browser = await chromium.launch();
// Pages load Mermaid from jsDelivr. Point MERMAID_JS at a local copy to build offline.
const mermaidJs = process.env.MERMAID_JS;
async function context(opts) {
  const ctx = await browser.newContext(opts);
  if (mermaidJs) await ctx.route(/cdn\.jsdelivr\.net\/npm\/mermaid@/, r => r.fulfill({ path: mermaidJs, contentType: 'text/javascript' }));
  return ctx;
}
for (const skill of skills) {
  const dir = join(here, skill);
  const out = join(dir, 'slides');
  mkdirSync(out, { recursive: true });
  const clips = join(dir, 'clips.cjs');
  if (existsSync(clips)) {
    await require(clips).record(context, dir);
  }
  const ctx = await context({ viewport: { width: 1920, height: 1080 } });
  const page = await ctx.newPage();
  await page.goto(pathToFileURL(join(dir, 'slides.html')).href);
  await page.evaluate(() => document.fonts.ready);
  // Slides that render Mermaid set window.slidesReady to a promise.
  await page.evaluate(() => window.slidesReady);
  for (const el of await page.$$('section.slide')) {
    const id = await el.getAttribute('id');
    await el.screenshot({ path: join(out, `${id}.png`) });
  }
  await ctx.close();
  console.log(`${skill}: slides rendered`);
}
await browser.close();
})();
