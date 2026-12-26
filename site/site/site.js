'use strict';
const root = document.documentElement, $ = s => document.querySelector(s), ar = () => root.lang === 'ar';
const keep = (k, v) => { try { localStorage.setItem(k, v) } catch (e) {} };
const calm = matchMedia('(prefers-reduced-motion: reduce)');

const LOOKS = {
  atelier: ['Atelier', 'Plaster in soft window light.', 'جصّ في ضوء نافذة هادئ.'],
  liquid: ['Liquid Glass', 'Thick clear glass that bends what is behind it.', 'زجاج شفاف سميك يكسر ما وراءه.'],
  ashref: ['Ashref', 'Soft slate and teal, with a deep blue side panel.', 'أزرق رمادي هادئ ولوح جانبي أزرق عميق.'],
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
  store: ['Store', 'Applications with pictures and one button to install them.', 'المتجر', 'تطبيقات بصورها، وزر واحد لتثبيتها.'],
  workspace: ['Workspace', 'Sets up the windows you need for work or study in one press.', 'مساحة العمل', 'ترتّب النوافذ التي تحتاجها للعمل أو الدراسة بضغطة واحدة.'],
  security: ['Security Center', 'Reads the real state of the firewall, updates and encryption, and says what to do.', 'مركز الأمان', 'يقرأ الحالة الفعلية للجدار الناري والتحديثات والتشفير، ويقول ما العمل.'],
  share: ['Quick Share', 'Sends files between computer and phone. Scan the code, no application needed on the phone.', 'المشاركة السريعة', 'ترسل الملفات بين الحاسوب والهاتف. امسح الرمز، ولا يحتاج الهاتف إلى تطبيق.'],
  vault: ['Vault', 'Keeps your passwords encrypted on this computer.', 'الخزنة', 'تحفظ كلمات مرورك مشفّرة على هذا الحاسوب.'],
  weather: ['Weather', 'The coming days for your town.', 'الطقس', 'الأيام القادمة في مدينتك.'],
  terminal: ['Terminal', 'Choose its colours, font, cursor and transparency.', 'الطرفية', 'اختر ألوانها وخطها ومؤشرها وشفافيتها.'],
  monitor: ['System Monitor', 'Shows what uses the processor and the memory.', 'مراقب النظام', 'يبيّن ما الذي يستهلك المعالج والذاكرة.'],
  calendar: ['Calendar', 'Your days and appointments.', 'التقويم', 'أيامك ومواعيدك.'],
  notes: ['Notes', 'Write it down before it is gone.', 'الملاحظات', 'اكتبها قبل أن تنساها.'],
  calculator: ['Calculator', 'Type a whole calculation or press the keys.', 'الحاسبة', 'اكتب العملية كاملة أو اضغط الأزرار.'],
  settings: ['Settings', 'Pick a design here. It changes icons, menus, windows and the arrangement of the desktop.', 'الإعدادات', 'اختر التصميم من هنا، فتتغير الأيقونات والقوائم والنوافذ وترتيب سطح المكتب.'],
};
const ICON = {share: 'Share', monitor: 'Monitor'};
let app = 'store';

function words() {
  document.querySelectorAll('[data-ar]').forEach(e => { e.dataset.en ??= e.textContent; e.textContent = ar() ? e.dataset.ar : e.dataset.en });
  $('#lang').textContent = ar() ? 'English' : 'العربية'; $('#lang').lang = ar() ? 'en' : 'ar';
  $('#scheme').setAttribute('aria-label', ar() ? 'نهار أو ليل' : 'Day or night');
  face(); tell(); release();
}
function face() {
  const {look, scheme} = root.dataset, l = LOOKS[look], src = `site/shots/${look}-${scheme}.webp`, p = $('#about');
  $('#logo').src = `site/icons/logo${look === 'ashref' ? '' : '-' + look}.svg`; root.style.setProperty('--soft', `url("${new URL(`site/faces/${look}-${scheme}-soft.webp`, location.href)}")`);
  if ($('#shot').getAttribute('src') !== src) $('#shot').src = src;
  p.replaceChildren(Object.assign(document.createElement('b'), {textContent: l[0]}), ' ', ar() ? l[2] : l[1], ' ',
    ar() ? 'اختر وجهًا آخر من الشريط في الأسفل، وستلبسه هذه الصفحة أيضًا.' : 'Pick another from the dock below and this page wears it too.');
  document.querySelectorAll('#faces button').forEach(b => { b.setAttribute('aria-pressed', b.dataset.look === look); b.style.backgroundImage = `url(site/faces/${b.dataset.look}-${scheme}.webp)` });
}
let want = null;       // the last press wins, also when an earlier picture arrives later
async function dress(change, from) {
  const next = want = {look: root.dataset.look, scheme: root.dataset.scheme, ...want, ...change};
  keep('look', next.look); keep('scheme', next.scheme);
  const pic = new Image(); pic.src = `site/shots/${next.look}-${next.scheme}.webp`;
  await Promise.race([pic.decode().catch(() => {}), new Promise(r => setTimeout(r, 900))]);
  if (want !== next) return;
  const put = () => { Object.assign(root.dataset, next); face() };
  if (!document.startViewTransition || calm.matches) return put();
  const b = from.getBoundingClientRect(), x = b.x + b.width / 2, y = b.y + b.height / 2, r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  const t = document.startViewTransition(put); try { await t.ready } catch (e) { return }
  root.animate({clipPath: [`circle(0 at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`]}, {duration: 620, easing: 'cubic-bezier(.5,0,.2,1)', pseudoElement: '::view-transition-new(root)'});
}
function tell() {
  const a = APPS[app]; $('#appname').textContent = ar() ? a[2] : a[0]; $('#apptext').textContent = ar() ? a[3] : a[1];
  const i = $('#appshot'), src = `site/apps/${app}.webp`; i.alt = a[0]; if (i.getAttribute('src') !== src) i.src = src;
  document.querySelectorAll('#dock button').forEach(b => { const on = b.dataset.app === app; b.setAttribute('aria-selected', on); b.tabIndex = on ? 0 : -1; b.setAttribute('aria-label', ar() ? APPS[b.dataset.app][2] : APPS[b.dataset.app][0]); b.title = b.getAttribute('aria-label') });
}
function open(name) { app = name; tell(); const w = $('#window'); w.classList.remove('go'); void w.offsetWidth; w.classList.add('go') }

for (const [n, l] of Object.entries(LOOKS)) {
  const b = Object.assign(document.createElement('button'), {type: 'button', title: l[0]}); b.dataset.look = n; b.setAttribute('aria-label', l[0]);
  b.onclick = () => dress({look: n}, b); $('#faces').append(b);
}
for (const n of Object.keys(APPS)) {
  const b = Object.assign(document.createElement('button'), {type: 'button', id: 'tab-' + n}); b.dataset.app = n; b.setAttribute('role', 'tab'); b.setAttribute('aria-controls', 'window');
  b.append(Object.assign(new Image(52, 52), {src: `site/icons/${n}.svg`, alt: '', loading: 'lazy'})); b.onclick = () => open(n); $('#dock').append(b);
}
$('#dock').onkeydown = e => {
  const d = {ArrowRight: 1, ArrowLeft: -1}[e.key]; if (!d) return;
  const k = Object.keys(APPS), n = k[(k.indexOf(app) + (ar() ? -d : d) + k.length) % k.length]; e.preventDefault(); open(n); $('#tab-' + n).focus();
};
$('#scheme').onclick = e => dress({scheme: (want || root.dataset).scheme === 'dark' ? 'light' : 'dark'}, e.currentTarget);
$('#lang').onclick = () => { root.lang = ar() ? 'en' : 'ar'; root.dir = ar() ? 'rtl' : 'ltr'; keep('lang', root.lang); words() };
$('#watch').onclick = e => { e.preventDefault(); $('#film').scrollIntoView(); $('#video').play().catch(() => {}) };

/* the newest release, straight from GitHub; what stands here is used when GitHub doesn't answer */
let now = {v: '4.7.2', size: 1646788608, date: '2026-12-25', base: 'https://github.com/achrefdjelid/ashref-os/releases/download/v4.7.2/ashref-os-4.7.2-amd64.iso'};
function release() {
  document.querySelectorAll('.ver').forEach(e => e.textContent = now.v);
  document.querySelectorAll('.iso').forEach(e => e.href = now.base); $('.sum').href = now.base + '.sha256';
  const d = new Date(now.date).toLocaleDateString(ar() ? 'ar-DZ' : 'en-GB', {day: 'numeric', month: 'long', year: 'numeric'}), g = (now.size / 1e9).toFixed(1);
  $('#when').textContent = ar() ? `صدر في ${d}، وحجمه ${g} غيغابايت` : `Released ${d}, ${g} GB`;
}
fetch('https://api.github.com/repos/achrefdjelid/ashref-os/releases/latest').then(r => r.ok ? r.json() : null).then(j => {
  const iso = j && j.assets.find(a => a.name.endsWith('.iso')); if (!iso) return;
  now = {v: j.tag_name.replace(/^v/, ''), size: iso.size, date: j.published_at, base: iso.browser_download_url}; release();
}).catch(() => {});
if (!LOOKS[root.dataset.look]) root.dataset.look = 'atelier';
words();
