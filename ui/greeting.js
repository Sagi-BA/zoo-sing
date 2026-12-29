// The greeting on the video. It is drawn here on a canvas of the video's own shape, so the editor shows
// exactly the picture that is later laid over the frames. All measures are in a 560x560 frame and are
// kept as parts of its width.
const FRAME = 560, LIMIT_CHARS = 60, LIMIT_LINES = 3, SMALLEST = .07, USUAL = .1, LARGEST = .24, EDGE = .015;
const IDEAS = ['מזל טוב!', 'יום הולדת שמח', 'אוהבים אותך', 'תודה!'];
// Four ready looks, each with its own outline or backing, so it reads on any picture.
const LOOKS = [
  { id: 'classic', name: 'קלאסי', font: "'Zoo Rubik'", scale: 1, fill: '#ffffff', stroke: '#1b1440' },
  { id: 'label', name: 'תווית', font: "'Zoo Rubik'", scale: 1, fill: '#ffffff', box: '#1b1440eb' },
  { id: 'party', name: 'חגיגי', font: "'Zoo Karantina'", scale: 1.35, fill: '#ffc93c', stroke: '#1b1440' },
  { id: 'sticker', name: 'מדבקה', font: "'Zoo Rubik'", scale: 1, fill: '#1b1440', box: '#ffffff', edge: '#ff5a78' },
];

const segmenter = window.Intl?.Segmenter && new Intl.Segmenter('he');
const letters = text => segmenter ? Array.from(segmenter.segment(text), part => part.segment) : Array.from(text);
// At most 60 characters (an emoji is one) on at most 3 lines.
const clipped = text => letters(text.split('\n').slice(0, LIMIT_LINES).join('\n')).slice(0, LIMIT_CHARS).join('');
const lookOf = greeting => LOOKS.find(look => look.id === greeting.look) || LOOKS[0];
const measure = document.createElement('canvas').getContext('2d');

// Direction of a paragraph: its first letter decides, as dir="auto" does in the writing field.
const directionOf = paragraph => /[\u0590-\u05ff]/.test(paragraph.match(/\p{L}/u)?.[0] || '') ? 'rtl' : 'ltr';
// Safari's engine (WebKit) can put an emoji on the wrong side of an English word on a canvas. Each emoji
// gets invisible marks of the direction it has anyway, for drawing only; the saved text is not touched.
function marked(paragraph, direction) {
  const parts = letters(paragraph), base = direction === 'rtl' ? 'R' : 'L';
  let last = base;
  const strong = parts.map(part => {
    if (/[\u0590-\u05ff]/.test(part)) return last = 'R';
    if (/\p{L}/u.test(part)) return last = 'L';
    return /\p{Nd}/u.test(part) ? last : null;      // digits lean on the letters before them
  });
  return parts.map((part, i) => {
    if (!/\p{Extended_Pictographic}|\p{Regional_Indicator}/u.test(part)) return part;
    const before = strong.slice(0, i).reverse().find(Boolean) || base, after = strong.slice(i + 1).find(Boolean) || base;
    const mark = (before === after ? before : base) === 'R' ? '\u200f' : '\u200e';
    return mark + part + mark;
  }).join('');
}

function setFont(context, look, size) {
  context.font = `700 ${size * FRAME * look.scale}px ${look.font}, 'Zoo Rubik', sans-serif`;
}

// Breaks the text into lines that fit the frame; nothing when three lines are not enough at this size.
function layout(text, look, size) {
  setFont(measure, look, size);
  const px = size * FRAME * look.scale, padX = px * .34, padY = px * .16, height = px * 1.16;
  const room = FRAME * (1 - 2 * EDGE) - 2 * padX;
  const fits = line => measure.measureText(line).width <= room;
  const lines = [], directions = [];
  for (const written of text.trim().split('\n')) {
    const direction = directionOf(written), paragraph = marked(written, direction);
    let line = '';
    for (const word of paragraph.split(' ')) {
      const joined = line ? `${line} ${word}` : word;
      if (fits(joined)) { line = joined; continue; }
      if (line) lines.push(line);
      line = '';
      for (const letter of letters(word)) {
        if (line && !fits(line + letter)) { lines.push(line); line = ''; }
        line += letter;
      }
    }
    lines.push(line);
    while (directions.length < lines.length) directions.push(direction);
  }
  if (lines.length > LIMIT_LINES) return null;
  const width = Math.max(...lines.map(line => measure.measureText(line).width)) + 2 * padX;
  return { lines, directions, size, px, height, width, tall: lines.length * height + 2 * padY };
}

// The largest size up to the wanted one at which the text still takes three lines at most.
function wrapped(text, look, size) {
  let result = layout(text, look, size);
  while (!result && size > .02) result = layout(text, look, size *= .95);
  return result;
}

const covered = (x, y, block, box) =>
  Math.max(0, Math.min(x + block.width / 2, box[2] * FRAME) - Math.max(x - block.width / 2, box[0] * FRAME)) *
  Math.max(0, Math.min(y + block.tall / 2, box[3] * FRAME) - Math.max(y - block.tall / 2, box[1] * FRAME));

// Where the text goes until the visitor moves it: under the mouth; if it cannot be read there, above
// the eyes (covering the crown or the background); otherwise wherever it hides the least of the face.
function automatic(text, look, zones, zoom) {
  let { mouth, eyes } = zones;
  if (zoom) {   // the zoom effect pushes the face away from its centre on the beat
    const [cx, cy] = zones.centre;
    const grown = box => box.map((v, i) => (i % 2 ? cy : cx) + (v - (i % 2 ? cy : cx)) * 1.09);
    mouth = grown(mouth); eyes = grown(eyes);
  }
  const sizes = [];
  for (let size = USUAL; size > SMALLEST; size -= .005) sizes.push(size);
  sizes.push(SMALLEST);
  const blocks = sizes.map(size => layout(text, look, size)).filter(Boolean);
  const x = FRAME / 2, low = block => FRAME * (1 - EDGE) - block.tall / 2, high = block => FRAME * EDGE + block.tall / 2;
  for (const block of blocks) if (low(block) - block.tall / 2 >= mouth[3] * FRAME) return { block, x, y: low(block) };
  for (const block of blocks) if (high(block) + block.tall / 2 <= eyes[1] * FRAME) return { block, x, y: high(block) };
  const block = wrapped(text, look, SMALLEST);
  let best = null;
  for (let y = low(block); y >= high(block); y -= 4) {
    const cost = covered(x, y, block, mouth) + covered(x, y, block, eyes);
    if (!best || cost < best.cost) best = { cost, y };
  }
  return { block, x, y: best ? best.y : FRAME / 2 };
}

// Block, centre and angle of the greeting, always inside the frame.
function place(greeting, zones, zoom) {
  const text = greeting?.text.trim();
  if (!text) return null;
  const look = lookOf(greeting);
  if (!greeting.moved) return { ...automatic(text, look, zones, zoom), angle: 0, look };
  const angle = greeting.angle, turn = angle * Math.PI / 180;
  const c = Math.abs(Math.cos(turn)), s = Math.abs(Math.sin(turn));
  let block = wrapped(text, look, greeting.size), bw, bh;
  for (let i = 0; i < 4; i++) {
    bw = block.width * c + block.tall * s; bh = block.width * s + block.tall * c;
    const shrink = FRAME / Math.max(bw, bh);
    if (shrink >= 1) break;
    block = wrapped(text, look, block.size * shrink * .99);
  }
  const inside = (v, span) => Math.min(FRAME - span / 2, Math.max(span / 2, v));
  return { block, x: inside(greeting.x * FRAME, bw), y: inside(greeting.y * FRAME, bh), angle, look };
}

function draw(canvas, spot) {
  const context = canvas.getContext('2d'), scale = canvas.width / FRAME;
  context.setTransform(1, 0, 0, 1, 0, 0);
  context.clearRect(0, 0, canvas.width, canvas.height);
  if (!spot) return;
  const { block, look } = spot;
  context.setTransform(scale, 0, 0, scale, spot.x * scale, spot.y * scale);
  context.rotate(spot.angle * Math.PI / 180);
  if (look.box) {
    const w = block.width, h = block.tall, r = Math.min(block.px * .45, h / 2);
    const inset = look.edge ? block.px * .06 : 0;
    context.beginPath();
    context.moveTo(-w / 2 + r, -h / 2 + inset);
    context.arcTo(w / 2 - inset, -h / 2 + inset, w / 2 - inset, h / 2 - inset, r);
    context.arcTo(w / 2 - inset, h / 2 - inset, -w / 2 + inset, h / 2 - inset, r);
    context.arcTo(-w / 2 + inset, h / 2 - inset, -w / 2 + inset, -h / 2 + inset, r);
    context.arcTo(-w / 2 + inset, -h / 2 + inset, w / 2 - inset, -h / 2 + inset, r);
    context.closePath();
    context.fillStyle = look.box;
    context.fill();
    if (look.edge) { context.strokeStyle = look.edge; context.lineWidth = inset * 2; context.stroke(); }
  }
  setFont(context, look, block.size);
  context.textAlign = 'center';
  context.textBaseline = 'middle';
  block.lines.forEach((line, i) => {
    const y = (i - (block.lines.length - 1) / 2) * block.height + block.px * .03;
    context.direction = block.directions[i];
    if (look.stroke) {
      context.lineJoin = 'round';
      context.lineWidth = block.px * .19;
      context.strokeStyle = look.stroke;
      context.shadowColor = '#0008'; context.shadowBlur = block.px * .18 * scale; context.shadowOffsetY = block.px * .06 * scale;
      context.strokeText(line, 0, y);
      context.shadowColor = 'transparent';
    }
    context.fillStyle = look.fill;
    context.fillText(line, 0, y);
  });
}

// Text measured before its font has arrived would be laid out differently.
const fontsFor = text => Promise.all([`700 40px 'Zoo Rubik'`, `700 40px 'Zoo Karantina'`].map(font => document.fonts.load(font, `${text} א a`)));

async function greetingPng(greeting, zones, zoom, side) {
  await fontsFor(greeting.text);
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = side;
  draw(canvas, place(greeting, zones, zoom));
  return canvas.toDataURL('image/png');
}

// The full-screen editor. `state.greeting` is what it edits; `hooks` connect it to the main screen.
function greetingEditor(root, state, hooks) {
  const $ = selector => root.querySelector(selector);
  const editor = $('.editor'), view = $('.view'), board = $('.board'), still = $('.still'), words = $('.words');
  const field = $('.editor textarea'), count = $('.count'), size = $('.size input'), angle = $('.angle input');
  const wait = $('.wait'), retry = $('.wait button'), across = $('.guide.across'), down = $('.guide.down');
  const frames = state.frames ||= {};
  const viewport = window.visualViewport;
  let context = null, spot = null, open = false, failed = false, timer = 0, full = 0, pointers = new Map(), from = null;

  const fresh = () => ({ text: '', look: 'classic', x: .5, y: .85, size: USUAL, angle: 0, moved: false });
  const current = () => state.greeting ||= fresh();
  const zoom = () => context.effects.includes('zoom');

  function redraw() {
    if (!open) return;
    const greeting = current();
    spot = place(greeting, context.zones, zoom());
    draw(words, spot);
    if (greeting.moved && spot) { greeting.x = spot.x / FRAME; greeting.y = spot.y / FRAME; }
    size.value = ((greeting.moved ? greeting.size : spot?.block.size) || USUAL) * 100;
    angle.value = greeting.angle;
    count.textContent = `${letters(greeting.text).length}/${LIMIT_CHARS}`;
    words.setAttribute('aria-label', greeting.text ? `תצוגת הברכה: ${greeting.text}` : 'תצוגת הסרטון');
    for (const node of root.querySelectorAll('.looks button')) node.setAttribute('aria-pressed', node.dataset.look === greeting.look);
  }

  // What is on the screen becomes the visitor's own placement, and stays where it is put.
  function take() {
    const greeting = current();
    if (greeting.moved || !spot) return;
    Object.assign(greeting, { x: spot.x / FRAME, y: spot.y / FRAME, size: spot.block.size, angle: 0, moved: true });
  }

  function showFrame() {
    const url = frames[context.key];
    if (url) { still.src = url; clearTimeout(timer); }
    still.hidden = !url;
    wait.hidden = !!url;
    wait.firstElementChild.textContent = failed ? 'לא הצלחנו לטעון את התצוגה. אפשר להמשיך לכתוב.' : 'טוען תצוגה…';
    retry.hidden = !failed;
  }
  function request() {
    failed = false;
    showFrame();
    if (frames[context.key]) return;
    clearTimeout(timer);
    timer = setTimeout(() => { failed = true; showFrame(); }, 25000);
    hooks.send({ key: context.key, animal: context.animal, effects: context.effects });
  }

  // The keyboard takes part of the screen: the editor follows what is left, so the text stays in sight.
  function fit() {
    if (!open || !viewport) return;
    full = Math.max(full, viewport.height);
    editor.style.height = `${viewport.height}px`;
    editor.style.top = `${viewport.offsetTop}px`;
    editor.classList.toggle('typing', root.getRootNode().activeElement === field && viewport.height < full * .78);
  }

  function close() {
    if (!open) return;
    open = false;
    clearTimeout(timer);
    pointers.clear();
    field.blur();
    editor.hidden = true;
    if (state.greeting && !state.greeting.text.trim()) state.greeting = null;
    hooks.closed();
  }

  $('.ok').onclick = close;
  $('.erase').onclick = () => { state.greeting = null; close(); };
  $('.reset').onclick = () => { Object.assign(current(), { x: .5, y: .85, size: USUAL, angle: 0, moved: false }); redraw(); };
  retry.onclick = request;
  field.oninput = () => {
    const text = clipped(field.value);
    if (text !== field.value) field.value = text;
    current().text = text;
    fontsFor(text).then(redraw);
    redraw();
  };
  field.onfocus = field.onblur = () => setTimeout(fit, 50);
  $('.ideas').replaceChildren(...IDEAS.map(idea => {
    const node = document.createElement('button');
    node.type = 'button'; node.textContent = idea;
    node.onclick = () => { current().text = field.value = idea; fontsFor(idea).then(redraw); redraw(); };
    return node;
  }));
  $('.looks').replaceChildren(...LOOKS.map(look => {
    const node = document.createElement('button');
    node.type = 'button'; node.textContent = look.name; node.dataset.look = look.id;
    node.onclick = () => { current().look = look.id; redraw(); };
    return node;
  }));
  size.min = SMALLEST * 100; size.max = LARGEST * 100;
  size.oninput = () => { take(); current().size = size.value / 100; redraw(); };
  angle.oninput = () => { take(); const v = Number(angle.value); current().angle = Math.abs(v) < 4 ? 0 : v; redraw(); };

  // One finger drags; two fingers also resize and turn. The centre and 0 degrees attract gently.
  const points = () => [...pointers.values()];
  function begin() {
    const [a, b] = points();
    const greeting = current();
    from = a && {
      a, b, x: greeting.moved ? greeting.x : (spot?.x ?? 0) / FRAME, y: greeting.moved ? greeting.y : (spot?.y ?? 0) / FRAME,
      size: greeting.moved ? greeting.size : spot?.block.size, angle: greeting.angle,
    };
  }
  view.addEventListener('pointerdown', e => {
    if (e.target === retry) return;
    e.preventDefault();
    field.blur();
    if (pointers.size > 1) return;
    view.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    begin();
  });
  view.addEventListener('pointermove', e => {
    if (!pointers.has(e.pointerId) || !spot) return;
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const [a, b] = points(), width = board.clientWidth;
    let dx = a.x - from.a.x, dy = a.y - from.a.y;
    if (b) { dx = (dx + b.x - from.b.x) / 2; dy = (dy + b.y - from.b.y) / 2; }
    else if (!current().moved && Math.hypot(dx, dy) < 5) return;      // a tap does not move anything
    take();
    const greeting = current();
    if (b) {
      const apart = (p, q) => Math.hypot(q.x - p.x, q.y - p.y), heading = (p, q) => Math.atan2(q.y - p.y, q.x - p.x) * 180 / Math.PI;
      greeting.size = Math.min(LARGEST, Math.max(SMALLEST, from.size * apart(a, b) / Math.max(20, apart(from.a, from.b))));
      let turned = from.angle + heading(a, b) - heading(from.a, from.b);
      turned = ((turned + 540) % 360) - 180;
      greeting.angle = Math.abs(turned) < 5 ? 0 : Math.round(turned);
    }
    const x = from.x + dx / width, y = from.y + dy / width;
    greeting.x = Math.abs(x - .5) < .025 ? .5 : x;
    greeting.y = Math.abs(y - .5) < .025 ? .5 : y;
    across.hidden = greeting.y !== .5;
    down.hidden = greeting.x !== .5;
    redraw();
  });
  const lift = e => {
    if (!pointers.delete(e.pointerId)) return;
    across.hidden = down.hidden = true;
    begin();
  };
  view.addEventListener('pointerup', lift);
  view.addEventListener('pointercancel', lift);
  // Safari on iPhone zooms the page on two fingers unless each of these is refused.
  for (const name of ['gesturestart', 'gesturechange', 'gestureend']) editor.addEventListener(name, e => e.preventDefault());
  editor.addEventListener('touchmove', e => { if (e.touches.length > 1 || view.contains(e.target)) e.preventDefault(); }, { passive: false });
  // Keys typed here belong to the text, not to the page's shortcuts.
  for (const name of ['keydown', 'keyup', 'keypress']) editor.addEventListener(name, e => {
    e.stopPropagation();
    if (name === 'keydown' && e.key === 'Escape') close();
  });
  viewport?.addEventListener('resize', fit);
  viewport?.addEventListener('scroll', fit);

  return {
    get open() { return open; },
    show(next) {
      context = next;
      open = true;
      editor.hidden = false;
      field.value = current().text;
      across.hidden = down.hidden = true;
      full = viewport?.height || 0;
      fit();
      request();
      redraw();
      fontsFor(current().text).then(redraw);
    },
    receive(frame) {
      if (!frame) return;
      if (frame.url) frames[frame.key] = frame.url;
      else if (frame.failed && state.frameFailure !== frame.id) {
        state.frameFailure = frame.id;
        if (open && frame.key === context.key) { failed = true; clearTimeout(timer); }
      }
      if (open) showFrame();
    },
    dispose() {
      viewport?.removeEventListener('resize', fit);
      viewport?.removeEventListener('scroll', fit);
    },
  };
}

