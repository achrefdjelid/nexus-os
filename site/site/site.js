'use strict';
const root = document.documentElement, $ = s => document.querySelector(s), $$ = s => document.querySelectorAll(s), ar = () => root.lang === 'ar';
const keep = (k, v) => { try { localStorage.setItem(k, v) } catch (e) {} };
const calm = matchMedia('(prefers-reduced-motion: reduce)');
const el = (tag, more = {}, ...inside) => { const e = Object.assign(document.createElement(tag), more); e.append(...inside); return e };

const LOOKS = {
  atelier: ['Atelier', 'Plaster in soft window light. This is how the system looks when you start it for the first time.', 'جصّ في ضوء نافذة هادئ. هكذا يبدو النظام عند أول تشغيل.'],
  liquid: ['Liquid Glass', 'Thick clear glass that bends what is behind it.', 'زجاج شفاف سميك يكسر ما وراءه.'],
  ashref: ['Ashref', 'Soft slate and teal, with a deep blue side panel. The design it all began with.', 'أزرق رمادي هادئ ولوح جانبي أزرق عميق. التصميم الذي بدأ به كل شيء.'],
  haven: ['Haven', 'A calm white home with one warm light.', 'بيت أبيض هادئ وضوء دافئ واحد.'],
  onyx: ['Onyx', 'Lenses of polished black glass on a blue haze.', 'عدسات من زجاج أسود مصقول فوق ضباب أزرق.'],
  aurora: ['Aurora', 'Milky glass with mint and lilac glowing at its edges.', 'زجاج حليبي يتوهّج بالنعناع والليلك عند حوافه.'],
  ember: ['Ember', 'Smoked amber glass in front of a warm light.', 'زجاج كهرماني مدخّن أمام ضوء دافئ.'],
  monolith: ['Monolith', 'Thick white slabs before midnight blue.', 'ألواح بيضاء سميكة أمام أزرق منتصف الليل.'],
  clay: ['Clay', 'Matt blocks in sage, slate and lilac.', 'قوالب مطفية بلون المريمية والأردواز والليلك.'],
  denim: ['Denim', 'Keys pressed out of one pale sheet.', 'أزرار مضغوطة من صفيحة فاتحة واحدة.'],
  clear: ['Clear Glass', 'Transparent glass with bright rims.', 'زجاج شفاف بحواف لامعة.'],
};
const APPS = {
  store: ['Store', 'Applications with pictures, one button to install them and one to update them all.', 'المتجر', 'تطبيقات بصورها، وزر واحد لتثبيتها وآخر لتحديثها كلها.'],
  files: ['Files', 'Your folders, drives and USB sticks.', 'الملفات', 'مجلداتك وأقراصك وذواكر USB.'],
  workspace: ['Workspace', 'Work, study and projects, each with its own apps, files and tasks.', 'مساحة العمل', 'العمل والدراسة والمشاريع، لكل منها تطبيقاته وملفاته ومهامه.'],
  hub: ['System Hub', 'How your computer is doing, on one page.', 'مركز النظام', 'حالة حاسوبك في صفحة واحدة.'],
  share: ['Quick Share', 'Sends files between computer and phone. Scan the code; the phone needs no application.', 'المشاركة السريعة', 'ترسل الملفات بين الحاسوب والهاتف. امسح الرمز، ولا يحتاج الهاتف إلى تطبيق.'],
  security: ['Security Center', 'Reads the real state of firewall, updates and encryption, and says what to do.', 'مركز الأمان', 'يقرأ الحالة الفعلية للجدار الناري والتحديثات والتشفير، ويقول ما العمل.'],
  vault: ['Vault', 'Keeps your passwords encrypted on this computer.', 'الخزنة', 'تحفظ كلمات مرورك مشفّرة على هذا الحاسوب.'],
  settings: ['Settings', 'Pick a design here. It changes icons, menus, windows and the arrangement of the desktop.', 'الإعدادات', 'اختر التصميم من هنا، فتتغير الأيقونات والقوائم والنوافذ وترتيب سطح المكتب.'],
  terminal: ['Terminal', 'Choose its colours, font, cursor and transparency.', 'الطرفية', 'اختر ألوانها وخطها ومؤشرها وشفافيتها.'],
  editor: ['Text Editor', 'For letters, lists and code.', 'محرّر النصوص', 'للرسائل والقوائم والشيفرة.'],
  reader: ['Reader', 'Reads PDF documents. Turn them dark, mark them, present them.', 'القارئ', 'يقرأ ملفات PDF. اجعلها داكنة، علّم عليها، اعرضها.'],
  notes: ['Notes', 'Write it down before it is gone.', 'الملاحظات', 'اكتبها قبل أن تنساها.'],
  calendar: ['Calendar', 'Your days and appointments.', 'التقويم', 'أيامك ومواعيدك.'],
  clock: ['Clock', 'World time, alarms, timer and stopwatch.', 'الساعة', 'توقيت العالم والمنبّهات والمؤقّت وساعة الإيقاف.'],
  weather: ['Weather', 'Now, the next hours and the week.', 'الطقس', 'الآن والساعات القادمة والأسبوع.'],
  calculator: ['Calculator', 'Type a whole calculation or press the keys.', 'الحاسبة', 'اكتب العملية كاملة أو اضغط الأزرار.'],
  media: ['Media Player', 'Plays music and video.', 'مشغّل الوسائط', 'يشغّل الموسيقى والفيديو.'],
  images: ['Image Viewer', 'Looks through a folder of pictures.', 'عارض الصور', 'يتصفّح مجلدًا من الصور.'],
  screenshot: ['Screenshot', 'Photographs the screen, a window or an area, and lets you draw on it.', 'لقطة الشاشة', 'تصوّر الشاشة أو نافذة أو جزءًا منها، وترسم عليها.'],
  recorder: ['Screen Recorder', 'Makes a film of the screen, with sound.', 'مسجّل الشاشة', 'يصوّر الشاشة فيديو مع الصوت.'],
  memos: ['Voice Memos', 'Records what you say.', 'المذكرات الصوتية', 'تسجّل ما تقوله.'],
  monitor: ['System Monitor', 'Shows what uses the processor and the memory.', 'مراقب النظام', 'يبيّن ما الذي يستهلك المعالج والذاكرة.'],
  backup: ['Backup', 'Keeps older versions of your files on another drive.', 'النسخ الاحتياطي', 'يحفظ نسخًا سابقة من ملفاتك على قرص آخر.'],
  archive: ['Archive Manager', 'Opens and makes ZIP files and other archives.', 'مدير الأرشيف', 'يفتح ملفات ZIP وغيرها وينشئها.'],
  browser: ['Web Browser', 'A small browser of its own, beside Brave.', 'متصفح الويب', 'متصفح صغير خاص بالنظام، إلى جانب Brave.'],
  welcome: ['Welcome', 'A short tour on the first day.', 'مرحبًا', 'جولة قصيرة في اليوم الأول.'],
};
const logo = n => `site/icons/logo${n === 'ashref' ? '' : '-' + n}.svg`, here = p => `url("${new URL(p, location.href)}")`;
let app = 'store';

function words() {
  $$('[data-ar]').forEach(e => { e.dataset.en ??= e.textContent; e.textContent = ar() ? e.dataset.ar : e.dataset.en });
  $('#lang').textContent = ar() ? 'English' : 'العربية'; $('#lang').lang = ar() ? 'en' : 'ar';
  $('#scheme').setAttribute('aria-label', ar() ? 'نهار أو ليل' : 'Day or night');
  const t = $('#video').textTracks[0]; if (t) t.mode = ar() ? 'showing' : 'disabled';
  face(); tell(); release(); news();
}
function face() {
  const {look, scheme} = root.dataset, l = LOOKS[look], src = `site/shots/${look}-${scheme}.webp`;
  $$('img.logo').forEach(i => { if (i.getAttribute('src') !== logo(look)) i.src = logo(look) }); $('#tab').href = logo(look);
  root.style.setProperty('--wall', here(`site/walls/${look}-${scheme}.webp`));
  if ($('#shot').getAttribute('src') !== src) $('#shot').src = src;
  $('#askshot').src = `site/shots/ask-${scheme}.webp`;
  $('#facename').textContent = l[0]; $('#about').textContent = ar() ? l[2] : l[1];
  $$('#faces button,#ring button').forEach(b => b.setAttribute('aria-pressed', b.dataset.look === look));
}
let want = null;       // the last press wins, also when an earlier picture arrives later
async function dress(change, from) {
  const next = want = {look: root.dataset.look, scheme: root.dataset.scheme, ...want, ...change};
  keep('look', next.look); keep('scheme', next.scheme);
  const load = src => { const i = new Image(); i.src = src; return i.decode().catch(() => {}) }, top = $('#hero').getBoundingClientRect().bottom > 0;
  await Promise.race([load(top ? `site/walls/${next.look}-${next.scheme}.webp` : `site/shots/${next.look}-${next.scheme}.webp`), new Promise(r => setTimeout(r, 900))]);
  if (want !== next) return;
  const put = () => { Object.assign(root.dataset, next); face() };
  if (!document.startViewTransition || calm.matches) return put();
  const b = from.getBoundingClientRect(), x = b.x + b.width / 2, y = b.y + b.height / 2, r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  const t = document.startViewTransition(put); try { await t.ready } catch (e) { return }
  root.animate({clipPath: [`circle(0 at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`]}, {duration: 700, easing: 'cubic-bezier(.5,0,.2,1)', pseudoElement: '::view-transition-new(root)'});
}
function tell() {
  const a = APPS[app]; $('#appname').textContent = ar() ? a[2] : a[0]; $('#apptext').textContent = ar() ? a[3] : a[1]; $('#appicon').src = `site/icons/${app}.svg`;
  const i = $('#appshot'), src = `site/apps/${app}.webp`; i.alt = a[0]; if (i.getAttribute('src') !== src) i.src = src;
  $$('#dock button').forEach(b => { const on = b.dataset.app === app; b.setAttribute('aria-selected', on); b.tabIndex = on ? 0 : -1; b.lastChild.textContent = APPS[b.dataset.app][ar() ? 2 : 0] });
}
function open(name, look) {
  app = name; tell(); const w = $('#window'); w.classList.remove('go'); void w.offsetWidth; w.classList.add('go');
  if (look && w.getBoundingClientRect().top < 0) w.scrollIntoView({block: 'start'});
}

for (const n of Object.keys(LOOKS)) {
  for (const where of ['#ring', '#faces']) {
    const b = el('button', {type: 'button', title: LOOKS[n][0]}, el('img', {src: logo(n), alt: ''})); b.dataset.look = n; b.setAttribute('aria-label', LOOKS[n][0]);
    b.onclick = () => dress({look: n}, b); $(where).append(b);
  }
  $('#all').append(el('img', {src: logo(n), alt: '', loading: 'lazy'}));
}
for (const n of Object.keys(APPS)) {
  const b = el('button', {type: 'button', id: 'tab-' + n}, Object.assign(new Image(60, 60), {src: `site/icons/${n}.svg`, alt: '', loading: 'lazy'}), el('span'));
  b.dataset.app = n; b.setAttribute('role', 'tab'); b.setAttribute('aria-controls', 'window'); b.onclick = () => open(n, true); $('#dock').append(b);
}
$('#dock').onkeydown = e => {
  const d = {ArrowRight: 1, ArrowLeft: -1}[e.key]; if (!d) return;
  const k = Object.keys(APPS), n = k[(k.indexOf(app) + (ar() ? -d : d) + k.length) % k.length]; e.preventDefault(); open(n); $('#tab-' + n).focus();
};
$('#scheme').onclick = e => dress({scheme: (want || root.dataset).scheme === 'dark' ? 'light' : 'dark'}, e.currentTarget);
$$('[data-say]').forEach(b => b.onclick = () => dress(b.dataset.say === 'liquid' ? {look: 'liquid'} : {scheme: b.dataset.say}, b));
$('#lang').onclick = () => { root.lang = ar() ? 'en' : 'ar'; root.dir = ar() ? 'rtl' : 'ltr'; keep('lang', root.lang); words() };
// the film exists twice: wide for a computer, tall for a phone held upright; a film that is already playing is left alone
const tall = matchMedia('(max-aspect-ratio: 3/4) and (max-width: 760px)'), film = () => {
  const v = $('#video'), up = tall.matches, src = up ? 'site/film-phone.mp4' : 'site/film.mp4', s = v.querySelector("source");
  if (!v.paused || v.currentTime || s.getAttribute('src') === src) return;
  s.src = src; v.poster = up ? 'site/film-phone.jpg' : 'site/film.jpg'; v.classList.toggle('tall', up); v.load();
};
film(); tall.addEventListener('change', film);
$('#watch').onclick = e => { e.preventDefault(); $('#film').scrollIntoView(); $('#video').play().catch(() => {}) };

/* the eleven logos go round the name; they wait while one is pointed at, and stand still for people who asked for calm */
const ring = $('#ring'), stars = [...ring.children]; let turn = 1.25, speed = 1, slow = false, seen = true, last = 0, came = performance.now();
function place(now) {
  const w = ring.clientWidth, h = ring.clientHeight, s = stars[0].offsetWidth, start = calm.matches ? 1 : Math.min(1, (now - came) / 1300), k = 1 - (1 - start) ** 4;
  const rx = w < 760 ? w / 2 + s * .55 : Math.min(w / 2 - s * .52, w * .425), ry = h / 2 - s * .62;
  stars.forEach((b, i) => {
    const g = turn - (1 - k) * 2.4 + i / stars.length * Math.PI * 2, z = (Math.sin(g) + 1) / 2;
    b.style.transform = `translate(${Math.cos(g) * rx * k}px,${Math.sin(g) * ry * k}px) scale(${(.6 + z * .42) * (.3 + .7 * k)})`; b.style.zIndex = Math.round(z * 20);
  });
}
function go(now) {
  const d = Math.min(50, now - last); last = now; speed += ((slow ? 0 : 1) - speed) * .08;
  if (seen && !document.hidden) { if (!calm.matches) turn += d * .00011 * speed; place(now) }
  if (!calm.matches && seen) requestAnimationFrame(go);
}
ring.onpointerover = e => { if (e.pointerType === 'mouse') slow = !!e.target.closest('button') }; ring.onpointerleave = () => slow = false;
ring.addEventListener('focusin', e => { if (e.target.matches(':focus-visible')) slow = true }); ring.addEventListener('focusout', () => slow = false);
new IntersectionObserver(([e]) => { const was = seen; seen = e.isIntersecting; $('#bar').classList.toggle('away', e.intersectionRatio > .35); if (seen && !was && !calm.matches) requestAnimationFrame(go) }, {threshold: [0, .35, .6]}).observe($('#hero'));
addEventListener('resize', () => place(performance.now())); requestAnimationFrame(go);

/* News and download. The file news.json is written from the changelog with every version that is published; the image itself comes from GitHub's newest release.
   A version whose image is still on its way is not announced. */
const REPO = 'https://github.com/achrefdjelid/ashref-os'; let list = [], now = null;
const older = (a, b) => { const x = a.split('.').map(Number), y = b.split('.').map(Number); for (let i = 0; i < 3; i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) < (y[i] || 0); return false };
const day = d => new Date(d).toLocaleDateString(ar() ? 'ar-DZ' : 'en-GB', {day: 'numeric', month: 'long', year: 'numeric'});
function release() {
  if (!now) return;
  $$('.ver').forEach(e => e.textContent = now.v); $$('.iso').forEach(e => e.href = now.url); $('.sum').href = now.url + '.sha256';
  const g = now.size ? (now.size / 1e9).toFixed(1) : ''; $('#when').textContent = ar() ? `صدر في ${day(now.date)}${g && `، وحجمه ${g} غيغابايت`}` : `Released ${day(now.date)}${g && `, ${g} GB`}`;
}
function news() {
  const l = list.filter(x => !now || !older(now.v, x.v)); $('#news').hidden = !l.length; if (!l.length) return;
  $('#newsver').textContent = l[0].v; $('#newsline').textContent = l[0].line;
  $('#changes').replaceChildren(...l[0].parts.map(([title, items]) => el('div', {}, el('h3', {textContent: title}), el('ul', {}, ...items.map(i => el('li', {textContent: i}))))));
  $('#olders').replaceChildren(...l.slice(1).map(x => el('p', {}, el('b', {textContent: x.v}), ` ${x.line || x.parts.map(p => p[0]).join(', ')} `)), el('p', {}, el('a', {href: `${REPO}/blob/main/CHANGELOG.md`, textContent: ar() ? 'كل التغييرات' : 'All changes'})));
}
fetch('site/news.json').then(r => r.json()).then(j => {
  list = j; if (!now) now = {v: j[0].v, date: j[0].date, url: `${REPO}/releases/download/v${j[0].v}/ashref-os-${j[0].v}-amd64.iso`}; release(); news();
}).catch(() => {}).finally(() => fetch('https://api.github.com/repos/achrefdjelid/ashref-os/releases/latest').then(r => r.ok ? r.json() : null).then(j => {
  const iso = j && j.assets.find(a => a.name.endsWith('.iso')); if (!iso) return;
  now = {v: j.tag_name.replace(/^v/, ''), size: iso.size, date: j.published_at, url: iso.browser_download_url}; release(); news();
}).catch(() => {}));
if (!LOOKS[root.dataset.look]) root.dataset.look = 'atelier';
words();
