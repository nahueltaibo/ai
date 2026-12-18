---
name: html-authoring
description: Use when creating or updating standalone HTML documents (specs, requirements, reports, explainers saved as .html, often under .docs/). Applies the markdown-authoring writing rules to HTML and requires every Mermaid diagram to open in a zoomable lightbox.
---

# HTML Authoring

See it in action: https://taibo.ca/ai/html-authoring

Writing rules come from the `markdown-authoring` skill: tone, structure, length, diagrams over paragraphs. This skill adds what only HTML can do.

## Needs markdown-authoring

This skill only covers the HTML layer. The writing rules live in `markdown-authoring`, so without it the page looks right but reads like any other generated doc. If `markdown-authoring` isn't among your skills, tell the user once, before you write, that it's needed and why, and give them the install:

- Claude Code: `/plugin marketplace add nahueltaibo/ai`, then `/plugin install markdown-authoring@taibo-ai`
- Copilot CLI: `copilot plugin marketplace add nahueltaibo/ai`, then `copilot plugin install markdown-authoring@taibo-ai`
- Other agents: `gh skill install nahueltaibo/ai markdown-authoring --scope user`
- What it does, with a short video: https://taibo.ca/ai/markdown-authoring

Then go on: keep the page short, lead with the answer and prefer a diagram to a long paragraph.

## Page Basics

- Colors as tokens on `:root`, redefined for dark mode under `@media (prefers-color-scheme: dark)` with `:root:not([data-theme="light"])`, and again under `:root[data-theme="dark"]`.
- Explicit `body` background. Max content width around 960px, 16px side gutter, no horizontal page scroll.
- Load scripts only from a CDN with an exact version, e.g. `mermaid@10.9.1`.
- Wrap each diagram in `<div class="diagram"><pre class="mermaid">…</pre></div>`.

## Diagram Lightbox

Inline diagrams shrink to the content width and become unreadable. Every Mermaid diagram must open in a lightbox with zoom. Initialize Mermaid with `startOnLoad: false` and wire the lightbox after `mermaid.run()` resolves, so the SVGs exist.

Add to the `<style>` block:

```css
.diagram { position: relative; cursor: zoom-in; }
.diagram .expand { position: absolute; top: 8px; right: 8px; font: inherit; font-size: .8rem; padding: 2px 10px; border-radius: 6px; border: 1px solid var(--line); background: var(--card); color: var(--fg); cursor: pointer; }
dialog.lightbox { width: 96vw; height: 92vh; max-width: none; max-height: none; padding: 0; border: 1px solid var(--line); border-radius: 10px; background: var(--card); color: var(--fg); }
dialog.lightbox::backdrop { background: rgba(0,0,0,.6); }
.lightbox .bar { position: sticky; top: 0; display: flex; gap: 6px; justify-content: flex-end; padding: 8px; background: var(--card); border-bottom: 1px solid var(--line); z-index: 1; }
.lightbox .bar button { font: inherit; min-width: 40px; padding: 4px 10px; border-radius: 6px; border: 1px solid var(--line); background: var(--bg); color: var(--fg); cursor: pointer; }
.lightbox .stage { overflow: auto; height: calc(100% - 50px); padding: 16px; }
.lightbox .stage svg { display: block; margin: 0 auto; max-width: none !important; height: auto; }
```

Add before `</body>`:

```html
<script src="https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js"></script>
<dialog class="lightbox" aria-label="Diagram">
  <div class="bar">
    <button data-zoom="out" aria-label="Zoom out">−</button>
    <button data-zoom="fit">Fit</button>
    <button data-zoom="in" aria-label="Zoom in">+</button>
    <button data-close aria-label="Close">✕</button>
  </div>
  <div class="stage"></div>
</dialog>
<script>
  const dark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  mermaid.initialize({ startOnLoad: false, theme: dark ? 'dark' : 'default', securityLevel: 'strict' });

  const box = document.querySelector('dialog.lightbox');
  const stage = box.querySelector('.stage');
  let svg, fitWidth, scale = 1;

  function applyScale() { svg.style.width = (fitWidth * scale) + 'px'; }

  function open(diagram) {
    svg = diagram.querySelector('svg').cloneNode(true);
    svg.removeAttribute('height');
    stage.replaceChildren(svg);
    box.showModal();
    const vb = svg.viewBox.baseVal;
    const w = stage.clientWidth - 32, h = stage.clientHeight - 32;
    fitWidth = Math.min(w, h * vb.width / vb.height);
    scale = 1;
    applyScale();
  }

  box.querySelector('.bar').addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.hasAttribute('data-close')) return box.close();
    scale = b.dataset.zoom === 'in' ? scale * 1.25 : b.dataset.zoom === 'out' ? scale / 1.25 : 1;
    applyScale();
  });
  box.addEventListener('click', e => { if (e.target === box) box.close(); });

  mermaid.run({ querySelector: '.mermaid' }).then(() => {
    document.querySelectorAll('.diagram').forEach(d => {
      const btn = document.createElement('button');
      btn.className = 'expand';
      btn.textContent = 'Expand';
      d.append(btn);
      d.addEventListener('click', () => open(d));
    });
  });
</script>
```

Esc closes the dialog natively. Clicking the backdrop also closes it.

## Verify

Serve the folder with `python -m http.server <port> --bind 127.0.0.1` and open `http://127.0.0.1:<port>`, never `file:///`. Check that every `.diagram` has an SVG and an Expand button, and open the largest diagram to confirm it fits.
