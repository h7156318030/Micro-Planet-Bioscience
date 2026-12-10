const pptxgen = require('pptxgenjs');
const fs = require('fs');
const path = require('path');

const data = JSON.parse(fs.readFileSync(0, 'utf8'));
const { title, slides, output_path, subtitle = '', theme = 'teal' } = data;
if (!Array.isArray(slides) || slides.length === 0) throw new Error('slides must be a non-empty array');
const palettes = {
  teal: { navy: '102A43', accent: '12A89D', bg: 'F5F8FC', ink: '263B50' },
  blue: { navy: '142D4E', accent: '3978D5', bg: 'F4F7FC', ink: '263B50' },
  warm: { navy: '332B26', accent: 'C66B42', bg: 'FBF7F2', ink: '3E3935' },
};
if (!palettes[theme]) throw new Error('theme must be teal, blue, or warm');
const c = palettes[theme];
const pptx = new pptxgen();
const pkgPath = path.join(path.dirname(require.resolve('pptxgenjs')), '..', 'package.json');
const pptxVersion = JSON.parse(fs.readFileSync(pkgPath, 'utf8')).version;
pptx.layout = 'LAYOUT_WIDE';
pptx.author = 'Biomni-Lite';
pptx.subject = 'Generated with PptxGenJS';
pptx.title = title;
pptx.company = 'Biomni-Lite';
pptx.lang = 'zh-CN';
pptx.theme = { headFontFace: 'Aptos Display', bodyFontFace: 'Aptos', lang: 'zh-CN' };
pptx.defineSlideMaster({
  title: 'CONTENT', background: { color: c.bg },
  objects: [
    { rect: { x: 0, y: 0, w: 13.333, h: 0.10, line: { color: c.accent, transparency: 100 }, fill: { color: c.accent } } },
    { text: { text: 'BIOMNI  /  PRESENTATION', options: { x: 0.62, y: 7.16, w: 6, h: 0.18, fontFace: 'Aptos', fontSize: 8, color: '8292A3', margin: 0, breakLine: false } } },
  ],
  slideNumber: { x: 12.2, y: 7.11, w: 0.5, h: 0.2, color: '8292A3', fontFace: 'Aptos', fontSize: 9 },
});
for (let i = 0; i < slides.length; i++) {
  const item = slides[i];
  if (!item || typeof item !== 'object' || Array.isArray(item)) throw new Error(`slides[${i}] must be an object`);
  const slide = pptx.addSlide(i === 0 ? undefined : 'CONTENT');
  if (i === 0) {
    slide.background = { color: c.navy };
    slide.addShape(pptx.ShapeType.rect, { x: 0, y: 0, w: 0.14, h: 7.5, line: { color: c.accent, transparency: 100 }, fill: { color: c.accent } });
    slide.addText(String(title), { x: 0.85, y: 1.35, w: 11.3, h: 1.25, fontFace: 'Aptos Display', fontSize: 32, bold: true, color: 'FFFFFF', margin: 0.02, breakLine: false, fit: 'shrink' });
    if (subtitle) slide.addText(String(subtitle), { x: 0.9, y: 2.8, w: 10.8, h: 0.65, fontSize: 18, color: 'D5E1EC', margin: 0.02, fit: 'shrink' });
    slide.addText(String(item.heading || title), { x: 0.9, y: 4.0, w: 10.8, h: 0.68, fontSize: 22, bold: true, color: '8CE0D4', margin: 0.02, fit: 'shrink' });
    const bullets = Array.isArray(item.bullets) ? item.bullets : [];
    if (bullets.length) slide.addText(bullets.slice(0, 4).map(String).join('\n'), { x: 0.95, y: 4.9, w: 10.5, h: 1.55, fontSize: 16, color: 'FFFFFF', breakLine: false, bullet: { indent: 18 }, paraSpaceAfterPt: 9, margin: 0.03, fit: 'shrink' });
  } else {
    slide.addText(String(item.heading || `要点 ${i + 1}`), { x: 0.65, y: 0.55, w: 12, h: 0.65, fontFace: 'Aptos Display', fontSize: 25, bold: true, color: c.navy, margin: 0.02, fit: 'shrink' });
    const bullets = Array.isArray(item.bullets) ? item.bullets : [];
    bullets.slice(0, 5).forEach((b, j) => {
      const y = 1.55 + j * 0.92;
      slide.addShape(pptx.ShapeType.roundRect, { x: 0.72, y, w: 11.9, h: 0.72, rectRadius: 0.08, line: { color: 'FFFFFF', transparency: 100 }, fill: { color: 'FFFFFF' }, shadow: { type: 'outer', color: '9AA9B8', opacity: 0.10, blur: 1, angle: 45, distance: 1 } });
      slide.addShape(pptx.ShapeType.ellipse, { x: 0.97, y: y + 0.22, w: 0.25, h: 0.25, line: { color: c.accent, transparency: 100 }, fill: { color: c.accent } });
      slide.addText(String(b), { x: 1.42, y: y + 0.13, w: 10.8, h: 0.48, fontSize: 16, color: c.ink, margin: 0.02, valign: 'mid', fit: 'shrink' });
    });
    if (item.image) {
      const img = path.resolve(String(item.image));
      if (!fs.existsSync(img)) throw new Error(`image not found: ${img}`);
      slide.addImage({ path: img, x: 8.55, y: 5.95, w: 3.5, h: 0.9, sizing: { type: 'contain', x: 8.55, y: 5.95, w: 3.5, h: 0.9 } });
    }
    if (item.source) slide.addText(`来源：${String(item.source)}`, { x: 0.72, y: 6.77, w: 11.6, h: 0.22, fontSize: 9, color: '687D91', margin: 0, fit: 'shrink' });
  }
  if (item.notes) slide.addNotes(String(item.notes));
}
const output = path.resolve(output_path);
fs.mkdirSync(path.dirname(output), { recursive: true });
pptx.writeFile({ fileName: output }).then(() => {
  const stat = fs.statSync(output);
  process.stdout.write(JSON.stringify({ status: 'ok', path: output, slides: slides.length, bytes: stat.size, format: 'editable PPTX', engine: `PptxGenJS ${pptxVersion}` }));
}).catch(err => { console.error(err.stack || err); process.exit(1); });
