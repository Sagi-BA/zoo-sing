// The main screen: "[animal] sings [song] with [effects]". Every choice is made here in the browser;
// Python renders the video, decodes audio and finds the face of an uploaded pet. Files go to it through
// hidden Streamlit upload widgets, so large ones are not turned into JSON.
const ICON = {
  chevron: 'M5 9l7 7 7-7',
  soundOn: 'M11 5L6 9H2v6h4l5 4z M15.5 8.5a5 5 0 0 1 0 7 M19 5a10 10 0 0 1 0 14',
  soundOff: 'M11 5L6 9H2v6h4l5 4z M22 9l-6 6 M16 9l6 6',
  paw: 'M12 13c-3 0-5 3-5 5s2 2 5 2 5 0 5-2-2-5-5-5z M6 9v2 M10 5v3 M14 5v3 M18 9v2',
  camera: 'M4 8h3l2-3h6l2 3h3v11H4z M12 10a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7z',
  mic: 'M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3z M19 10v2a7 7 0 0 1-14 0v-2 M12 19v3',
  upload: 'M12 15V3 M7 8l5-5 5 5 M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4',
  confetti: 'M4 20l4-12 8 8z M14 4v3 M20 10h-3 M18 4l-3 4',
  lights: 'M9 18h6 M10 22h4 M8.5 14.5a6 6 0 1 1 7 0c-.7.6-.5 1.5-.5 2.5H9c0-1 .2-1.9-.5-2.5z',
  glasses: 'M2 9h20 M3 9v3a4 4 0 0 0 8 0V9 M13 9v3a4 4 0 0 0 8 0V9',
  crown: 'M3 19h18 M4 15L2 6l6 4 4-6 4 6 6-4-2 9z',
  disco: 'M12 2v4 M12 6a8 8 0 1 0 0 16 8 8 0 0 0 0-16z M4 14h16 M12 6c-4 4-4 12 0 16 M12 6c4 4 4 12 0 16',
  notes: 'M9 18V5l12-2v13 M6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M18 19a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  equalizer: 'M5 20v-6 M10 20V8 M15 20V4 M20 20v-9',
  zoom: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14z M21 21l-5-5 M11 8v6 M8 11h6',
};
const svg = (name, size = 22, width = 2) =>
  `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${width}" stroke-linecap="round" stroke-linejoin="round"><path d="${ICON[name]}"/></svg>`;

// One background colour per song, in the order of the list; recordings and uploads have their own.
const GROUNDS = ['#ffc93c', '#ff9a76', '#8fd0ff', '#d3b3ff', '#7fe3b8', '#ffb3c7', '#ffd977', '#a8e06a', '#9fb6ff'];
const COLOURS = ['#69edc1', '#ff5a78', '#ffc846', '#50aaff', '#ff6ec8'];

const screens = new WeakMap();

const PHOTO = ['jpg', 'jpeg', 'png', 'webp'];
const LATE = 'הזמן לעריכה עבר. אפשר ליצור סרטון חדש.';
const AUDIO = ['mp3', 'wav', 'm4a', 'aac', 'ogg', 'flac', 'webm', 'opus', 'mpeg'];
const LIMIT = 30 * 1024 * 1024;       // the same as server.maxUploadSize

export default function ({ parentElement, data, setTriggerValue }) {
  let screen = screens.get(parentElement);
  if (!screen || !screen.app.isConnected) screens.set(parentElement, screen = build(parentElement, data));
  screen.send = setTriggerValue;
  screen.update(data);
  return () => screen.pauseWhenGone();
}

function build(root, first) {
  const $ = selector => root.querySelector(selector);
  const app = $('.app'), disc = $('.disc'), windowBox = $('.window'), pic = $('.pic'), poster = $('.poster'), clips = $('.clips');
  const paint = $('.paint'), light = $('.light'), sound = $('.sound'), hint = $('.hint'), audio = $('audio');
  const sheet = $('.sheet'), shade = $('.shade'), toast = $('.toast');
  const calm = matchMedia('(prefers-reduced-motion:reduce)');
  // Kept on window so the choices survive if Streamlit builds the component again.
  const state = window.zooSentence ||= { animal: 0, song: null, fx: [], muted: true, heard: false, seen: {} };
  let waiting = false, recording = null, result = null, api;
  const resultBox = $('.result'), video = $('.result video'), note = $('.note'), share = $('.share'), download = $('.download');
  let pending = null;                 // the upload waiting for its sender to confirm the right to use it
  let data = first, open = null, opener = null, toastTimer = 0, alive = true, editedFrom = null;
  const videos = new Map();           // loops of the chosen animal and its two neighbours

  fonts(first.fonts);
  const viewport = document.querySelector('meta[name=viewport]');
  if (viewport && !viewport.content.includes('viewport-fit')) viewport.content += ', viewport-fit=cover';

  // The uploaded pet, when there is one, comes before the built-in animals as number -1.
  const ids = () => [...(data.pet ? [-1] : []), ...data.animals.map((_, i) => i)];
  const who = id => id === -1 ? data.pet : data.animals[id];
  const animal = () => who(state.animal) || data.animals[0];
  const allSongs = () => [...data.clips, ...data.songs];
  const song = () => allSongs().find(s => s.id === state.song) || data.songs[0] || data.clips[0];
  const ground = s => s.id === 'mic' ? '#ff9a76' : s.id === 'file' ? '#7fe3b8' : GROUNDS[data.songs.indexOf(s) % GROUNDS.length];
  // Glasses and crown need marked eyes, which an uploaded photo does not have.
  const offered = () => data.effects.filter(e => !animal().own || !e.eyes);
  const chosen = () => offered().filter(e => state.fx.includes(e.id));
  const greeted = () => state.greeting?.text.trim() || '';
  const greetingKey = () => JSON.stringify(greeted() ? state.greeting : null);

  function render() {
    const a = animal(), s = song(), fx = chosen();
    app.style.setProperty('--ground', s ? ground(s) : GROUNDS[0]);
    word('animal', a.name, `החלפת חיה, כעת ${a.name}`);
    $('.verb').textContent = a.female ? 'שרה את' : 'שר את';
    // With nothing to sing yet, the sentence itself invites a recording.
    const title = s ? s.title : 'ההקלטה שלך';
    word('song', title, s ? `החלפת שיר, כעת ${title}` : 'בחירת שיר: הקליטו או העלו');
    const effects = fx.length === 0 ? 'בלי אפקטים' : fx.length === 1 ? fx[0].name : `${fx.length} אפקטים`;
    word('fx', effects, `החלפת אפקטים, כעת ${fx.map(e => e.name).join(', ') || 'בלי אפקטים'}`);
    windowBox.setAttribute('aria-label', `${a.name}. החליקו או השתמשו בחצים להחלפת חיה`);
    renderPicture();
    renderSound();
    renderGreeting();
    if (open) renderSheet();
    fit();
  }

  function word(kind, text, label) {
    const button = $(`[data-sheet=${kind}]`);
    button.innerHTML = `<span></span>${svg('chevron', 22, 3.5)}`;
    button.firstChild.textContent = text;
    button.setAttribute('aria-label', label);
  }

  // A long name gets smaller letters first, and only then three dots.
  function fit() {
    for (const button of root.querySelectorAll('.word')) {
      button.style.fontSize = '';
      const text = button.firstChild;
      let size = parseFloat(getComputedStyle(button).fontSize);
      const height = button.getBoundingClientRect().height;
      while (text.scrollWidth > text.clientWidth && size > 34) button.style.fontSize = `${size -= 2}px`;
      button.style.height = button.style.fontSize ? `${height}px` : '';
    }
  }

  function renderPicture() {
    const a = animal();
    if (poster.getAttribute('src') !== a.poster) { a.poster ? poster.src = a.poster : poster.removeAttribute('src'); }
    poster.style.visibility = a.poster ? '' : 'hidden';
    for (const name of ['glasses', 'crown']) {
      const layer = $(`.wear.${name}`);
      const url = a[name];
      layer.hidden = !(url && state.fx.includes(name));
      if (url && layer.getAttribute('src') !== url) layer.src = url;
      if (a.neck) layer.style.transformOrigin = `${a.neck[0] * 100}% ${a.neck[1] * 100}%`;
    }
    const list = ids(), at = Math.max(0, list.indexOf(state.animal));
    const near = [0, 1, list.length - 1].map(step => who(list[(at + step) % list.length]).video).filter(Boolean);
    for (const [url, video] of videos) if (!near.includes(url)) { video.removeAttribute('src'); video.load(); video.remove(); videos.delete(url); }
    for (const url of near) if (!videos.has(url)) {
      const video = document.createElement('video');
      Object.assign(video, { muted: true, loop: true, playsInline: true, preload: 'auto', src: url });
      video.setAttribute('muted', ''); video.setAttribute('playsinline', ''); video.setAttribute('aria-hidden', 'true');
      clips.append(video);
      videos.set(url, video);
    }
    for (const [url, video] of videos) {
      const on = url === a.video && !calm.matches && !result;
      video.classList.toggle('on', on);
      on ? video.play().catch(() => {}) : video.pause();
    }
  }

  function renderSound() {
    const s = song();
    if (s && audio.dataset.src !== s.url) { audio.dataset.src = s.url; audio.src = s.url; }
    const on = !state.muted;
    app.toggleAttribute('data-sound', on);
    sound.hidden = !s;                  // nothing to play, no button
    sound.innerHTML = svg(on ? 'soundOn' : 'soundOff', 24);
    sound.setAttribute('aria-pressed', on);
    sound.setAttribute('aria-label', on ? 'השתקת הצליל' : 'הפעלת הצליל');
    hint.hidden = state.heard || !s;
    // Quiet while recording, while the video is made and while it is on the screen.
    const quiet = recording || waiting || data.making || result;
    if (on && s && !quiet) audio.play().catch(error => { if (error.name === 'NotAllowedError') { state.muted = true; renderSound(); } });
    else audio.pause();
  }

  const element = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  };
  const button = (className, text, pick, icon) => {
    const node = element('button', className);
    node.type = 'button';
    node.innerHTML = `${icon ? svg(icon) : ''}<span></span>`;
    node.lastChild.textContent = text;
    node.onclick = pick;
    return node;
  };
  const chip = (key, icon, text, pressed, pick, picture) => {
    const node = button(pressed === null ? 'chip mine' : 'chip', text, pick, picture ? null : icon);
    if (picture) {
      const image = element('img');
      Object.assign(image, { src: picture, alt: '', draggable: false });
      node.prepend(image);
    }
    node.dataset.key = key;
    if (pressed !== null) node.setAttribute('aria-pressed', pressed);
    return node;
  };

  const TITLES = { animal: 'מי שר?', song: 'איזה שיר?', fx: 'אילו אפקטים?', record: 'הקלטה', pet: 'איפה הפה?', error: 'משהו השתבש',
    consent: 'לפני שמעלים', terms: 'תנאי שימוש' };
  // Sheets that hold their own state, or only offer a way back.
  const KEPT = ['record', 'pet', 'consent'];
  function renderSheet() {
    // These hold their own state, so a redraw would lose it.
    if (KEPT.includes(open) && sheet.dataset.kind === open) return;
    sheet.dataset.kind = open;
    const list = $('.options'), scroll = list.scrollTop, active = root.getRootNode().activeElement, focused = list.contains(active) && active.dataset.key;
    $('#sheet-title').textContent = TITLES[open];
    $('.done').textContent = KEPT.includes(open) || open === 'error' ? 'ביטול' : open === 'terms' ? 'סגירה' : 'סיימתי';
    const legal = $('.legal');
    legal.textContent = open === 'song' ? `${data.privacy} ${data.legal}` : open === 'pet' || open === 'record' ? data.privacy : '';
    if (open === 'song') {
      const credit = song()?.credit;
      if (credit) legal.prepend(`מנגינה: ${credit} · `);
      legal.append(' ', link('תנאי שימוש ודיווח', () => show('terms', opener)));
    }
    const items = [];
    if (open === 'animal') {
      if (data.pet) {
        items.push(chip('own', 'camera', data.pet.name, state.animal === -1, () => go(-1), data.pet.poster));
        items.push(chip('edit', 'camera', 'עריכת התמונה', null, () => show('pet', opener)));
      } else {
        items.push(chip('mine', 'camera', 'החיה שלי', null, () => data.mark ? show('pet', opener) : ask('photo')));
      }
      data.animals.forEach((a, i) => items.push(chip(a.name, 'paw', a.name, state.animal === i, () => go(i), a.thumb)));
    } else if (open === 'song') {
      const record = chip('record', 'mic', 'הקלטה', null, () => show('record', opener));
      const upload = chip('upload', 'upload', 'העלאה', null, () => ask('audio'));
      const tune = s => chip(s.id, s.id === 'mic' ? 'mic' : s.id === 'file' ? 'upload' : 'notes', s.title, s.id === song()?.id, () => { state.song = s.id; render(); });
      // The public site puts the visitor's own voice first, then the licensed songs, then upload.
      if (data.edition === 'public') {
        record.classList.add('first');
        const examples = data.songs.filter(s => s.example), others = allSongs().filter(s => !s.example);
        items.push(record, ...(examples.length ? [element('h3', 'group', 'לנסות'), ...examples.map(tune)] : []), ...others.map(tune), upload);
      } else items.push(record, upload, ...allSongs().map(tune));
    } else if (open === 'fx') {
      for (const e of offered()) items.push(chip(e.id, e.id, e.name, state.fx.includes(e.id), () => {
        state.fx = state.fx.includes(e.id) ? state.fx.filter(id => id !== e.id) : [...state.fx, e.id];
        render();
      }));
    } else if (open === 'consent') {
      items.push(...consent());
    } else if (open === 'terms') {
      items.push(...terms());
    } else if (open === 'record') {
      items.push(...recorder());
    } else if (open === 'pet') {
      items.push(...marker());
    } else {
      items.push(element('p', 'message', data.error.text));
      if (data.error.retry) items.push(button('wide', 'נסו שוב', () => { close(); data.error.retry === 'greet' ? regreet() : make(); }));
    }
    list.replaceChildren(...items);
    list.scrollTop = scroll;
    if (focused) list.querySelector(`[data-key="${CSS.escape(focused)}"]`)?.focus({ preventScroll: true });
  }

  function show(kind, from) {
    stopRecording(true);
    if (kind !== 'consent' && kind !== 'terms') pending = null;
    open = kind; opener = from;
    sheet.hidden = shade.hidden = false;
    sheet.dataset.kind = '';
    $('.options').scrollTop = 0;
    renderSheet();
    $('.done').focus({ preventScroll: true });
    $('.options [aria-pressed=true]')?.scrollIntoView({ block: 'nearest' });
  }
  function close() {
    stopRecording(true);
    if (!open) return;
    open = null;
    pending = null;
    sheet.hidden = shade.hidden = true;
    opener?.focus({ preventScroll: true });
  }

  function say(text, stays) {
    toast.textContent = text;
    toast.hidden = false;
    toast.dataset.stays = stays ? 'yes' : '';
    clearTimeout(toastTimer);
    if (!stays) toastTimer = setTimeout(() => toast.hidden = true, 3500);
  }

  // Files travel through the hidden Streamlit upload widgets.
  const input = kind => document.querySelector(`.st-key-pick_${kind} input[type=file]`);
  const link = (text, go) => { const node = element('button', 'link', text); node.type = 'button'; node.onclick = go; return node; };

  // Nothing is uploaded before its sender confirms the right to use it. The box is never pre-checked.
  function ask(kind, file) {
    pending = { kind, file };
    show('consent', opener || $('[data-sheet=song]'));
  }
  function consent() {
    const { kind, file } = pending;
    const label = element('label', 'agree'), box = element('input');
    box.type = 'checkbox';
    label.append(box, element('span', '', 'יש לי זכות להשתמש בקובץ הזה'));
    const chooser = element('input');
    Object.assign(chooser, { type: 'file', hidden: true,
      accept: (kind === 'photo' ? PHOTO : AUDIO).map(e => `.${e}`).join(',') + (kind === 'photo' ? ',image/jpeg,image/png,image/webp' : ',audio/*') });
    const hand = chosen => { if (chosen && box.checked) send(kind, chosen); };
    chooser.onchange = () => hand(chooser.files[0]);
    const go = button('wide', file ? 'העלאה' : 'בחירת קובץ', () => file ? hand(file) : chooser.click(), 'upload');
    go.disabled = true;
    box.onchange = () => go.disabled = !box.checked;
    const about = element('p', 'message', file ? file.name : kind === 'photo' ? 'תמונה של החיה שלכם' : 'שיר או קטע קול. מקובץ ארוך ניקח את 30 השניות הראשונות.');
    return [about, label, go, chooser, link('תנאי שימוש ודיווח על הפרה', () => show('terms', opener))];
  }
  function terms() {
    const lines = [
      'מותר להעלות ולהקליט רק תוכן שיש לכם זכות להשתמש בו: שלכם, או באישור בעל הזכויות.',
      'האחריות לתוכן ולשיתוף הסרטון היא שלכם.',
      'אין להשתמש באתר לפגיעה באדם, להתחזות או לתוכן פוגעני.',
      `הקבצים והסרטונים נמחקים מהשרת תוך כ-${data.minutes} דקות.`,
      'האתר מיועד לשימוש אישי ולא מסחרי, וניתן כמות שהוא.',
      data.analytics ? 'האתר משתמש ב-Google Analytics כדי לספור כניסות ויצירות. לשם כך Google שומרת עוגיות בדפדפן ומקבלת נתוני גלישה. שמות קבצים, הקלטות וטקסט הברכה לא נשלחים.' : '',
      data.contact ? `לדיווח על הפרת זכויות או תוכן פוגעני: ${data.contact}` : '',
    ].filter(Boolean).map(text => element('p', 'message', text));
    if (pending) lines.push(button('wide', 'חזרה להעלאה', () => show('consent', opener)));
    return lines;
  }
  function send(kind, file) {
    const target = input(kind);
    if (!target) return say('ההעלאה עדיין לא מוכנה, נסו שוב');
    const box = new DataTransfer();
    // A chosen or dropped file got here through the confirmation; the name says so to the server.
    box.items.add(kind === 'voice' ? file : new File([file], `consent~${file.name}`, { type: file.type }));
    target.files = box.files;
    target.dispatchEvent(new Event('change', { bubbles: true }));
  }
  // Runs before Streamlit sees the file, so a file it would reject gets a clear message.
  const chosenFile = e => {
    const widget = e.target.matches?.('input[type=file]') && e.target.closest('[class*=st-key-pick_]');
    const file = widget && e.target.files[0];
    if (!file) return;
    const kind = widget.className.match(/st-key-pick_(\w+)/)[1];
    const ext = file.name.split('.').pop().toLowerCase();
    const allowed = kind === 'photo' ? PHOTO : kind === 'drop' ? [...PHOTO, ...AUDIO] : AUDIO;
    const problem = !allowed.includes(ext) ? (kind === 'photo' ? 'בחרו תמונה: JPG, PNG או WEBP' : 'סוג הקובץ לא נתמך')
      : file.size > LIMIT ? 'הקובץ גדול מ-30MB' : '';
    if (problem) { e.stopImmediatePropagation(); e.target.value = ''; return say(problem); }
    close();
    say(PHOTO.includes(ext) ? 'מזהים את הפנים…' : 'טוען את הקול…', true);
  };
  window.addEventListener('change', chosenFile, true);

  const dragged = e => [...(e.dataTransfer?.types || [])].includes('Files');
  app.addEventListener('dragover', e => { if (dragged(e)) { e.preventDefault(); app.classList.add('dragging'); } });
  app.addEventListener('dragleave', e => { if (!app.contains(e.relatedTarget)) app.classList.remove('dragging'); });
  app.addEventListener('drop', e => {
    app.classList.remove('dragging');
    if (!dragged(e)) return;
    e.preventDefault();
    const file = e.dataTransfer.files[0];
    if (!file || waiting || result) return;
    const ext = file.name.split('.').pop().toLowerCase();
    if (![...PHOTO, ...AUDIO].includes(ext)) return say('סוג הקובץ לא נתמך');
    if (file.size > LIMIT) return say('הקובץ גדול מ-30MB');
    ask('drop', file);
  });

  // Recording: webm in Chrome and Firefox, mp4 (AAC) in Safari.
  function recorder() {
    const message = element('p', 'message', 'עד 30 שניות. לחצו והתחילו לשיר.');
    const start = button('wide', 'התחלת הקלטה', () => recording ? stopRecording(false) : startRecording(start, message), 'mic');
    return [message, start];
  }
  async function startRecording(control, message) {
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      message.textContent = 'ההקלטה לא זמינה כאן. צריך דפדפן עדכני וחיבור מאובטח (https). אפשר להעלות קובץ.';
      return;
    }
    const session = recording = { chunks: [] };
    renderSound();
    control.disabled = true;
    try {
      session.stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (recording !== session) return session.stream.getTracks().forEach(track => track.stop());
      const type = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4;codecs=mp4a.40.2', 'audio/mp4'].find(t => MediaRecorder.isTypeSupported(t));
      const rec = session.rec = new MediaRecorder(session.stream, type ? { mimeType: type } : {});
      rec.ondataavailable = e => e.data.size && session.chunks.push(e.data);
      rec.onstop = () => {
        session.stream.getTracks().forEach(track => track.stop());
        clearInterval(session.timer);
        if (session.cancelled) return;
        const mime = rec.mimeType || type || 'audio/webm';
        const ext = mime.includes('mp4') ? 'm4a' : mime.includes('ogg') ? 'ogg' : 'webm';
        recording = null;
        close();
        say('טוען את ההקלטה…', true);
        send('voice', new File(session.chunks, `recording.${ext}`, { type: mime.split(';')[0] }));
      };
      rec.start();
      control.disabled = false;
      control.lastChild.textContent = 'סיום ההקלטה';
      control.firstElementChild.replaceWith(element('i', 'dot'));
      const began = Date.now();
      const tick = () => {
        const seconds = Math.floor((Date.now() - began) / 1000);
        const left = element('b', 'left', String(Math.max(0, 30 - seconds)));
        message.replaceChildren('מקליטים… נשארו ', left, ' שניות');
        if (seconds >= 30) stopRecording(false);
      };
      tick();
      session.timer = setInterval(tick, 200);
    } catch (error) {
      if (recording === session) recording = null;
      control.disabled = false;
      message.textContent = 'אין גישה למיקרופון. אשרו את ההרשאה בדפדפן, או העלו קובץ.';
      renderSound();
    }
  }
  function stopRecording(cancel) {
    const session = recording;
    if (!session) return;
    session.cancelled = cancel;
    if (cancel) recording = null;
    if (session.rec?.state === 'recording') session.rec.stop();
    else session.stream?.getTracks().forEach(track => track.stop());
    if (cancel) renderSound();
  }

  // Marking the mouth on an uploaded photo.
  function marker() {
    const mark = data.mark;
    let point = mark.point && [...mark.point];
    const message = element('p', 'message');
    const box = element('div', 'marker'), image = element('img'), dot = element('i');
    image.src = mark.photo; image.alt = 'התמונה שהעליתם. לחצו על מרכז הפה'; image.draggable = false;
    box.append(image, dot);
    const label = element('label', 'size', 'גודל הפנים'), size = element('input');
    Object.assign(size, { type: 'range', min: 65, max: 155, step: 5, value: mark.scale });
    label.append(size);
    const done = button('wide', 'סיימתי', () => { close(); say('מכינים את החיה…', true); api.send('pet', { point, scale: Number(size.value) }); });
    const place = () => {
      dot.hidden = !point;
      done.disabled = !point;
      message.textContent = point ? 'בדקו שהעיגול במרכז הפה. לחיצה בתמונה מזיזה אותו.' : 'לחצו על מרכז הפה בתמונה.';
      if (point) { dot.style.left = `${point[0] * 100}%`; dot.style.top = `${point[1] * 100}%`; }
    };
    image.onclick = e => {
      const r = image.getBoundingClientRect();
      point = [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))];
      place();
    };
    place();
    return [message, box, label, done, button('chip mine', 'תמונה אחרת', () => ask('photo'), 'camera')];
  }

  // The greeting. Its start is written on the button once there is one.
  function renderGreeting() {
    const text = greeted().replace(/\s+/g, ' '), short = letters(text);
    const start = short.length > 9 ? `${short.slice(0, 8).join('')}…` : text;
    const main = $('.greet'), again = $('.regreet');
    main.textContent = text ? start : '+ ברכה';
    main.setAttribute('aria-label', text ? `עריכת הברכה: ${text}` : 'הוספת ברכה');
    again.textContent = text ? 'עריכת ברכה' : '+ ברכה';
    main.disabled = waiting || !!data.making;
  }
  const picture = async () => greeted()
    ? greetingPng(state.greeting, animal().zones, chosen().some(e => e.id === 'zoom'), data.greetSide) : null;

  function editGreeting(from) {
    // The server has already deleted what the video was made from; the video itself stays.
    if (result?.gone) return tooLate();
    const a = animal(), effects = chosen().map(e => e.id).sort();
    const id = a.own ? -1 : state.animal;
    editedFrom = from;
    if (result) video.pause();
    editor.show({ animal: id, effects, zones: a.zones, key: `${id}|${a.own ? `${a.poster.length}${a.poster.slice(-24)}` : ''}|${effects}` });
  }
  function tooLate() {
    if (result) result.gone = true;
    note.textContent = LATE;
  }
  function greetingClosed() {
    render();
    editedFrom?.focus({ preventScroll: true });
    // From the result screen a changed greeting is laid on the same video again.
    if (result && greetingKey() !== state.baked) regreet();
  }
  async function regreet() {
    waiting = true;
    renderSound();
    state.sending = greetingKey();
    try { api.send('greet', { greeting: await picture(), at: Date.now() }); }
    catch (error) { waiting = false; say('לא הצלחנו לצייר את הברכה'); }
  }

  // Making the video.
  async function make() {
    const s = song(), a = animal();
    if (!s) return show('song', $('[data-sheet=song]'));
    waiting = true;
    renderSound();
    $('.make').disabled = $('.greet').disabled = true;
    const job = { animal: a.own ? -1 : state.animal, song: s.id, effects: chosen().map(e => e.id) };
    try {
      state.sending = greetingKey();
      job.greeting = await picture();
    } catch (error) {
      waiting = false;
      render();
      return say('לא הצלחנו לצייר את הברכה');
    }
    api.send('make', job);
  }

  // The finished video.
  function showResult(next) {
    if (result) URL.revokeObjectURL(result.url);
    const bytes = Uint8Array.from(atob(next.video), c => c.charCodeAt(0));
    const file = new File([bytes], 'zoo-sing.mp4', { type: 'video/mp4' });
    result = { id: next.id, file, url: URL.createObjectURL(file) };
    close();
    resultBox.hidden = false;
    video.src = download.href = result.url;
    video.muted = false;
    note.textContent = '';
    $('.credit').textContent = next.credit ? `מנגינה: ${next.credit}` : '';
    share.hidden = !navigator.canShare?.({ files: [file] });
    // Some phones only allow sound after a tap; the video then starts muted.
    video.play().catch(() => { video.muted = true; note.textContent = 'לחצו על הרמקול בסרטון כדי לשמוע'; video.play().catch(() => {}); });
  }
  function hideResult(focus) {
    if (!result) return;
    video.pause(); video.removeAttribute('src'); video.load();
    URL.revokeObjectURL(result.url);
    result = null;
    resultBox.hidden = true;
    if (focus) $('.make').focus({ preventScroll: true });
  }
  $('.again').onclick = () => { state.seen.result = result.id; hideResult(true); api.send('again', true); render(); };
  share.onclick = async () => {
    const files = [result.file];
    const link = data.share.url || (location.protocol === 'https:' && !/^(localhost|127\.|192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.|\[::1\])/.test(location.hostname) ? location.origin + location.pathname : '');
    const payload = { files, ...(link ? { text: `${data.share.text} ${link}` } : {}) };
    try { await navigator.share(navigator.canShare(payload) ? payload : { files }); }
    catch (error) { if (error.name !== 'AbortError') note.textContent = 'אין שיתוף ישיר בדפדפן הזה. הורידו ושלחו את הסרטון.'; }
  };

  function go(index, from) {
    state.animal = index;
    render();
    if (from && !calm.matches) {
      windowBox.style.setProperty('--from', `${from}px`);
      windowBox.classList.remove('enter');
      void windowBox.offsetWidth;
      windowBox.classList.add('enter');
    }
  }
  // Right-to-left: dragging to the right brings the next animal in from the left.
  const step = direction => {
    const list = ids(), at = Math.max(0, list.indexOf(state.animal));
    go(list[(at + direction + list.length) % list.length], direction > 0 ? -40 : 40);
  };

  let start = null;
  disc.addEventListener('pointerdown', e => { start = { x: e.clientX, y: e.clientY }; disc.setPointerCapture(e.pointerId); });
  disc.addEventListener('pointerup', e => {
    if (!start) return;
    const dx = e.clientX - start.x, dy = e.clientY - start.y;
    start = null;
    if (Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy) * 1.3) step(dx > 0 ? 1 : -1);
  });
  disc.addEventListener('pointercancel', () => start = null);

  const keys = e => {
    if (!app.isConnected) return;
    if (e.key === 'Escape') return close();
    if (open || result || waiting) return;
    if (editor.open) return;
    const direction = { ArrowLeft: 1, ArrowRight: -1 }[e.key];
    if (direction) { e.preventDefault(); step(direction); }
  };
  window.addEventListener('keydown', keys);

  for (const button of root.querySelectorAll('.word')) button.onclick = () => show(button.dataset.sheet, button);
  shade.onclick = close;
  $('.done').onclick = close;
  $('.make').onclick = make;
  const editor = greetingEditor(root, state, { send: value => api.send('frame', value), closed: greetingClosed });
  $('.greet').onclick = () => editGreeting($('.greet'));
  $('.regreet').onclick = () => editGreeting($('.regreet'));
  sound.onclick = () => { state.muted = !state.muted; state.heard = true; renderSound(); };
  const resize = new ResizeObserver(() => { fit(); });
  resize.observe($('.column'));
  document.fonts.ready.then(fit);
  document.fonts.addEventListener('loadingdone', fit);

  // The effects drawn over the loop: a close preview, the finished video is drawn by the engine.
  const born = [];
  const spots = Array.from({ length: 22 }, (_, i) => ({ r: 30 + (i * 67) % 160, a: (i * 2.4) % 6.3, d: 6 + (i * 3) % 5, c: i % 5 }));
  const pieces = Array.from({ length: 46 }, (_, i) => ({ x: (i * 0.6180339) % 1, y: (i * 0.3819661 * 7) % 1, v: .07 + (i % 7) * .014, p: i * 1.7, w: .009 + (i % 4) * .002, c: i % 5 }));
  let clock = performance.now(), lastNote = 0;

  function frame(now) {
    if (!alive) return;
    requestAnimationFrame(frame);
    const a = animal(), video = videos.get(a.video);
    const playing = video && !calm.matches && video.readyState > 1;
    // The loop's own time keeps the crown and glasses on the head.
    const t = calm.matches ? .5 : playing ? video.currentTime : (now - clock) / 1000;
    const beat = calm.matches ? 0 : Math.max(0, Math.cos(2 * Math.PI * 2 * t)) ** 8;
    const size = windowBox.clientWidth, ratio = Math.min(2, devicePixelRatio || 1);
    for (const canvas of [paint, light]) if (canvas.width !== Math.round(size * ratio)) canvas.width = canvas.height = Math.round(size * ratio);
    const motion = playing && a.motion ? a.motion[Math.round(t * 25) % a.motion.length] : null;
    for (const name of ['glasses', 'crown']) {
      const layer = $(`.wear.${name}`);
      // The same turn and shift the engine gives the head in this frame.
      layer.style.transform = motion ? `translate(${motion[1] * size}px,${motion[2] * size}px) rotate(${-motion[0]}deg)` : '';
    }
    const has = id => state.fx.includes(id);
    const mouth = a.mouth || [.5, .65];
    pic.style.transformOrigin = `${mouth[0] * 100}% ${(mouth[1] - .12) * 100}%`;
    pic.style.transform = has('zoom') ? `scale(${1 + .09 * beat})` : '';
    pic.style.filter = has('disco') ? 'brightness(.82)' : '';

    const l = light.getContext('2d');
    l.clearRect(0, 0, light.width, light.height);
    const W = light.width;
    const glow = (x, y, radius, colour, strength) => {
      const g = l.createRadialGradient(x, y, 0, x, y, radius);
      g.addColorStop(0, colour); g.addColorStop(1, 'transparent');
      l.globalAlpha = strength; l.fillStyle = g; l.fillRect(x - radius, y - radius, radius * 2, radius * 2);
      l.globalAlpha = 1;
    };
    if (has('lights')) {
      const turn = Math.floor(t / 1.6);
      glow(0, 0, W * 1.05, COLOURS[turn % 5], .65 + .35 * beat);
      glow(W, 0, W * 1.05, COLOURS[(turn + 2) % 5], .65 + .35 * beat);
    }
    if (has('disco')) for (const s of spots) {
      const angle = s.a + t * (s.c % 2 ? .9 : -.7);
      glow(W / 2 + s.r / 140 * .55 * W * Math.cos(angle), W / 2 + s.r / 140 * .55 * W * Math.sin(angle), W * (s.d / 100 + .02 * beat), COLOURS[s.c], 1);
    }

    const c = paint.getContext('2d');
    const S = paint.width;
    c.clearRect(0, 0, S, S);
    if (has('confetti')) for (const p of pieces) {
      const y = ((p.y + p.v * t * 2) % 1.15 - .07) * S, x = (p.x + .025 * Math.sin(t * 2.2 + p.p)) * S, spin = t * 4 + p.p;
      c.save(); c.translate(x, y); c.rotate(spin); c.fillStyle = COLOURS[p.c];
      c.fillRect(-p.w * S / 2, -p.w * S * .8 * Math.abs(Math.cos(spin)), p.w * S, p.w * S * (.4 + 1.6 * Math.abs(Math.cos(spin))));
      c.restore();
    }
    if (has('notes')) {
      if (!calm.matches && now - lastNote > 420) { lastNote = now; born.push({ at: now, drift: Math.random() * 2 - 1, n: born.length ? born[born.length - 1].n + 1 : 0 }); }
      while (born.length && now - born[0].at > 1800) born.shift();
      const shown = calm.matches ? [{ at: now - 600, drift: -.8, n: 0 }, { at: now - 900, drift: .9, n: 1 }] : born;
      c.textAlign = 'center';
      for (const note of shown) {
        const age = (now - note.at) / 1800;
        c.globalAlpha = 1 - age ** 3;
        c.fillStyle = COLOURS[note.n % 5];
        c.font = `${S * (.07 + .05 * age)}px sans-serif`;
        c.fillText(['♪', '♫', '♥'][note.n % 3], (mouth[0] + note.drift * age * .28) * S, (mouth[1] - age * .42) * S);
      }
      c.globalAlpha = 1;
    }
    if (has('equalizer')) {
      // Inside the round window, so the bars stand on a line that fits the circle.
      c.globalAlpha = .85;
      for (let k = 0; k < 14; k++) {
        const value = .18 + .82 * Math.abs(Math.sin(k * 1.7 + t * 6.3)) * (.55 + .45 * beat);
        c.fillStyle = COLOURS[k % 5];
        c.fillRect(S * (.22 + k * .04), S * (.93 - .17 * value), S * .03, S * .17 * value);
      }
      c.globalAlpha = 1;
    }
  }
  requestAnimationFrame(frame);

  api = {
    app,
    update(next) {
      data = next;
      const seen = state.seen;
      const fresh = (key, item) => item && seen[key] !== item.id && (seen[key] = item.id);
      // A rerun has arrived, so whatever was being sent is in.
      if (toast.dataset.stays && !data.making) { toast.hidden = true; toast.dataset.stays = ''; }
      if (!data.making && !data.greeting) waiting = false;
      $('.make').disabled = waiting || data.making;
      editor.receive(data.frame);
      if (data.pet === null && state.animal === -1) state.animal = 0;
      // Switch to what has just arrived, also when Streamlit rebuilt the screen.
      if (fresh('select', data.select)) {
        if (data.select.song !== undefined) state.song = data.select.song;
        if (data.select.animal !== undefined) state.animal = data.select.animal;
        close();
        if (data.select.cut) say('השיר ארוך, ניקח את 30 השניות הראשונות');
      }
      if (!allSongs().some(s => s.id === state.song)) state.song = data.songs[0]?.id ?? data.clips[0]?.id ?? null;
      if (data.result && data.result.id !== seen.result && data.result.id !== result?.id) {
        // The greeting that was sent is now part of the video (a failure keeps the old one).
        if (data.result.id !== seen.shown) { seen.shown = data.result.id; state.baked = state.sending; }
        showResult(data.result);
      }
      // A finished video stays on the screen even after the server has deleted its copy.
      if (data.making) hideResult();
      if (data.expired && seen.expired !== data.expired) {
        seen.expired = data.expired;
        if (result) result.gone = true;
        else say('הקבצים שלכם נמחקו מהשרת');
      }
      if (data.late && seen.late !== data.late) { seen.late = data.late; tooLate(); }
      alive = true;
      render();
      if (data.mark && data.mark.id !== seen.mark) { seen.mark = data.mark.id; show('pet', $('[data-sheet=animal]')); }
      if (fresh('error', data.error)) show('error', $('.make'));
      if (data.warning && seen.warning !== data.warning) { seen.warning = data.warning; say(data.warning); }
    },
    pauseWhenGone() {
      setTimeout(() => {
        if (app.isConnected) return;
        alive = false; audio.pause(); video.pause(); stopRecording(true); resize.disconnect();
        window.removeEventListener('keydown', keys); window.removeEventListener('change', chosenFile, true); editor.dispose();
      }, 0);
    },
  };
  return api;
}

// Fonts must be declared on the page itself; a shadow root cannot declare them.
function fonts(css) {
  if (document.getElementById('zoo-fonts')) return;
  const style = document.createElement('style');
  style.id = 'zoo-fonts';
  style.textContent = css;
  document.head.append(style);
}
