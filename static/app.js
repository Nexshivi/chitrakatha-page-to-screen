const app = document.getElementById('app');
let config = { languages: {}, ready: true, user: null, books: [], googleClientId: '' };
let providers; // streaming services in India, loaded once

async function api(path, method = 'GET', data) {
  const res = await fetch(path, {
    method, headers: method === 'GET' ? {} : { 'Content-Type': 'application/json' },
    body: method === 'GET' ? undefined : JSON.stringify(data || {}),
  });
  const json = await res.json();
  if (!res.ok) throw new Error(json.error);
  return json;
}
// Run an action, show any error, then redraw.
const act = fn => async () => { try { await fn(); render(); } catch (e) { alert(e.message); } };

// h() builds elements with text nodes only, so user reviews can never inject HTML.
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) el.setAttribute(k, v === true ? '' : v);
  }
  el.append(...kids.flat().filter(k => k !== null && k !== false && k !== undefined));
  return el;
}

const langName = c => config.languages[c] || (c === 'en' ? 'English' : c?.toUpperCase());
const link = t => `#/title/${t.type}/${t.id ?? t.tmdbId}`;
const noImage = name => h('div', { class: 'noimg' }, name);
function image(path, size, name, alt = name ? `Poster of ${name}` : '') {
  if (!path) return noImage(name);
  const img = h('img', { src: `/img/${size}${path}`, alt, loading: 'lazy' });
  img.addEventListener('error', () => img.replaceWith(noImage(name)));
  return img;
}
const poster = (t, size = 'w342') => image(t.poster, size, t.title);

// A poster-style card. The book line appears only for titles we know come from a book.
const card = t => h('a', { class: 'card', href: link(t) },
  image(t.poster, 'w342', t.title, ''),
  t.score ? h('span', { class: 'badge score', 'aria-label': `Rated ${t.score} out of 10` }, `★ ${t.score}`) : null,
  t.type === 'tv' ? h('span', { class: 'badge kind' }, 'TV') : null,
  h('span', { class: 'shade' },
    h('strong', {}, t.title),
    h('small', {}, [t.year, langName(t.language), t.indian === false && 'International'].filter(Boolean).join(' · ')),
    t.book ? h('span', { class: 'book', title: `Based on the book ${t.book}` }, '📖 ', t.book) : null,
    t.why ? h('span', { class: 'why' }, '✓ ' + t.why.join(', ')) : null));

const grid = (list, empty = 'Nothing found. Try a different spelling or filter.') =>
  list.length ? h('div', { class: 'grid' }, list.map(card)) : h('p', { class: 'muted' }, empty);

const select = (name, label, options, value) => h('label', {}, h('span', { class: 'sr' }, label),
  h('select', { name }, options.map(([v, text]) => h('option', { value: v, selected: v === value }, text))));
const langSelect = v => select('lang', 'Language', [['', 'All languages'], ...Object.entries(config.languages)], v);

// Forms write their values into the URL, so every search can be shared as a link.
function form(route, ...kids) {
  return h('form', { class: 'bar', onsubmit: e => {
    e.preventDefault();
    const p = new URLSearchParams(new FormData(e.target));
    for (const [k, v] of [...p]) if (!v) p.delete(k);
    const next = `#/${route}?${p}`;
    if (location.hash === next) render(); else location.hash = next;
  } }, kids);
}

// "My streaming services" filter, remembered in this browser.
function myServices() {
  try { return JSON.parse(localStorage.getItem('services')) || []; } catch { return sessionServices; }
}
let sessionServices = [];
function saveServices(ids) {
  sessionServices = ids;
  try { localStorage.setItem('services', JSON.stringify(ids)); } catch {}
}
let ottOpen = false;
async function ottFilter() {
  try { providers ||= await api('/api/providers'); } catch { return null; }
  const chosen = new Set(myServices());
  const boxes = providers.map(p => h('label', { class: 'check' },
    h('input', { type: 'checkbox', value: p.id, checked: chosen.has(p.id) }), p.name));
  const panel = h('details', { class: 'ott', open: ottOpen },
    h('summary', {}, chosen.size ? `Showing only my streaming services (${chosen.size})` : 'Filter by my streaming services'),
    h('div', {}, boxes),
    h('button', { onclick: () => { saveServices([...panel.querySelectorAll('input:checked')].map(i => Number(i.value)).slice(0, 15)); ottOpen = false; render(); } }, 'Apply'), ' ',
    h('button', { class: 'ghost', onclick: () => { saveServices([]); render(); } }, 'Clear'));
  panel.addEventListener('toggle', () => { ottOpen = panel.open; });
  return panel;
}

async function home(p) {
  const q = p.get('q') || '', type = p.get('type') || (q ? 'all' : 'movie'), lang = p.get('lang') || '';
  const sort = p.get('sort') || 'popular', all = p.get('all') === '1', services = myServices().join(',');
  const search = form('',
    h('input', { name: 'q', type: 'search', value: q, placeholder: 'Search a film or show', 'aria-label': 'Title' }),
    select('type', 'Type', [['all', 'Films and TV'], ['movie', 'Films'], ['tv', 'TV shows']], q ? type : 'all'),
    langSelect(lang),
    select('sort', 'Order (when browsing)', [['popular', 'Popular'], ['rating', 'Top rated'], ['new', 'Newest']], sort),
    h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'all', value: '1', checked: all }), 'Include non-Indian'),
    h('button', {}, 'Search'));
  const hero = !q && h('section', { class: 'hero' },
    h('p', { class: 'eyebrow' }, 'Films · Television · Stories'),
    h('h1', {}, 'Find your next great story'),
    h('p', {}, 'Discover Indian films and shows, and the books behind some of them.'),
    h('div', { class: 'actions' },
      h('a', { class: 'button', href: '#/novel' }, 'Start with a book'),
      h('a', { class: 'button glass', href: '#/lists' }, 'Browse reading lists')));
  const head = [hero || h('h1', {}, 'Search'), search, await ottFilter()];
  if (q) {
    const { results } = await api('/api/search?' + new URLSearchParams({ q, type, lang, all: all ? '1' : '', providers: services }));
    return [...head, h('h2', {}, `Results for “${q}”`), grid(results)];
  }
  const types = type === 'all' ? ['movie', 'tv'] : [type];
  const sections = await Promise.all(types.map(async t => {
    const query = page => '/api/browse?' + new URLSearchParams({ type: t, lang, sort, page, providers: services });
    const data = await api(query(1));
    const g = grid(data.results);
    let page = 1;
    const more = data.pages > 1 && h('button', { class: 'more', onclick: async () => {
      more.disabled = true;
      try {
        const next = await api(query(++page));
        g.append(...next.results.map(card));
        if (page >= next.pages) more.remove();
      } catch (e) { page--; alert(e.message); }
      more.disabled = false;
    } }, 'Show more');
    return h('section', {}, h('h2', {}, t === 'movie' ? 'Films' : 'TV shows'), g, more);
  }));
  let rail = null;
  if (!services && !lang) {
    const found = await api('/api/from-books').catch(() => null);
    if (found?.results.length) rail = h('section', {}, h('h2', {}, 'Born on the page'),
      h('div', { class: 'rail' }, found.results.map(card)));
  }
  return [...head, rail, ...sections];
}

async function novel(p) {
  const q = p.get('q') || '', type = p.get('type') || 'movie', lang = p.get('lang') || '';
  const themes = p.get('themes') || '', exact = p.get('exact') || '';
  const search = form('novel',
    h('input', { name: 'q', type: 'search', value: q, required: true, placeholder: 'Name a novel, in English or an Indian script', 'aria-label': 'Book name', list: 'booklist' }),
    h('datalist', { id: 'booklist' }, config.books.map(b => h('option', { value: b }))),
    select('type', 'Show', [['movie', 'Similar films'], ['tv', 'Similar TV shows']], type),
    langSelect(lang), h('button', {}, 'Find'));
  const head = [h('h1', {}, 'From the page to the screen'), search];
  if (!q) return [...head, h('p', { class: 'muted' }, 'See the screen adaptation of a book, its cast, and Indian titles with similar themes.'),
    h('div', { class: 'chips' }, ['Me Before You', 'Five Point Someone', 'गोदान', 'பொன்னியின் செல்வன்', 'ആടുജീവിതം', 'পথের পাঁচালী']
      .map(b => h('a', { href: '#/novel?q=' + encodeURIComponent(b) }, b)))];

  const d = await api('/api/novel?' + new URLSearchParams({ q, type, lang, themes, exact, providers: myServices().join(',') }));
  const active = new Set(d.themes);
  const chips = d.allThemes.map(name => {
    const next = new Set(active);
    next.has(name) ? next.delete(name) : next.add(name);
    const params = new URLSearchParams({ q, type, lang, exact, themes: [...next].slice(-5).join(',') });
    return h('a', { href: '#/novel?' + params, class: active.has(name) ? 'on' : null, 'aria-pressed': String(active.has(name)) }, name);
  });
  const bookLink = name => h('a', { href: '#/novel?q=' + encodeURIComponent(name) }, name);
  return [...head, await ottFilter(),
    d.correctedTo && h('p', {}, `Showing results for “${d.correctedTo}”. `,
      h('a', { href: '#/novel?' + new URLSearchParams({ q, type, lang, exact: '1' }) }, `Search exactly for “${q}” instead`)),
    d.didYouMean.length ? h('p', {}, 'Did you mean: ', d.didYouMean.map(n => [bookLink(n), ' '])) : null,
    d.warnings.length ? h('p', { class: 'warn' }, [...new Set(d.warnings)].join(' ')) : null,
    d.book && h('p', { class: 'book' }, 'Book: ', h('strong', {}, d.book.title), d.book.author && ` by ${d.book.author}`),
    h('h2', {}, 'Screen adaptations'),
    d.adaptations.length ? d.adaptations.map(a => h('article', { class: 'adapt' },
      h('a', { href: link(a) }, poster(a)),
      h('div', {},
        h('h3', {}, h('a', { href: link(a) }, a.title), ` (${a.year || 'year unknown'})`),
        h('p', { class: 'muted' }, `${a.type === 'tv' ? 'TV show' : 'Film'} · ${langName(a.language)} · ${a.indian ? 'Indian' : 'Not an Indian production'} · Source: ${a.source}`),
        h('p', {}, a.overview),
        h('p', {}, h('strong', {}, 'Cast: '), a.cast.slice(0, 6).map(c => c.name).join(', ') || 'Not listed'))))
      : h('p', { class: 'muted' }, 'We found no adaptation in our sources. That does not prove none exists. Here are titles with similar themes.'),
    h('h2', {}, `Similar Indian ${type === 'tv' ? 'TV shows' : 'films'}`),
    h('p', { class: 'muted' }, 'Tap themes to adjust the matches (up to five).'),
    h('div', { class: 'chips' }, chips),
    grid(d.similar, d.themes.length ? 'No matches. Try other themes, languages or streaming services.' : 'We could not tell what this book is about. Pick a theme above.'),
    suggestBox(d.book?.title || q),
  ];
}

const needSignIn = what => h('p', { class: 'muted' },
  h('a', { href: '#/login' }, 'Log in'), ' or ', h('a', { href: '#/register' }, 'register'), ` to ${what}.`);

function suggestBox(book) {
  if (!config.user) return h('section', { class: 'suggest' }, h('h2', {}, 'Know an adaptation we missed?'), needSignIn('suggest one'));
  const found = h('div', {}), status = h('p', { role: 'status' });
  const bookInput = h('input', { value: book, maxlength: 200, 'aria-label': 'Book name', placeholder: 'Book name' });
  const titleInput = h('input', { type: 'search', maxlength: 200, required: true, 'aria-label': 'Film or show made from it', placeholder: 'Film or show made from it' });
  const note = h('input', { maxlength: 300, 'aria-label': 'Note', placeholder: 'Source or note (optional)' });
  const find = h('form', { class: 'bar', onsubmit: async e => {
    e.preventDefault();
    status.textContent = '';
    try {
      const { results } = await api('/api/search?' + new URLSearchParams({ q: titleInput.value, all: '1' }));
      found.replaceChildren(...results.slice(0, 5).map(r => h('div', { class: 'pick' }, poster(r, 'w92'),
        h('span', {}, `${r.title} (${r.year || '?'})`),
        h('button', { onclick: async () => {
          try {
            await api('/api/suggestions', 'POST', { book: bookInput.value, type: r.type, tmdbId: r.id, note: note.value });
            found.replaceChildren();
            status.textContent = 'Thank you. It will appear after a moderator approves it.';
          } catch (err) { status.textContent = err.message; }
        } }, 'Suggest this'))));
      if (!results.length) status.textContent = 'No title found. Try another spelling.';
    } catch (err) { status.textContent = err.message; }
  } }, bookInput, titleInput, note, h('button', {}, 'Find title'));
  return h('section', { class: 'suggest' }, h('h2', {}, 'Know an adaptation we missed?'), find, found, status);
}

async function lists(_, id) {
  if (!id) {
    const all = await api('/api/lists');
    return [h('h1', {}, 'Read it, then watch it'), h('div', { class: 'lists' },
      all.map(l => h('a', { href: '#/lists/' + l.id }, h('h3', {}, l.name), h('p', { class: 'muted' }, l.description))))];
  }
  const l = await api(`/api/lists/${encodeURIComponent(id)}?providers=${myServices().join(',')}`);
  return [h('p', {}, h('a', { href: '#/lists' }, '← All lists')), h('h1', {}, l.name), h('p', { class: 'muted' }, l.description),
    await ottFilter(), grid(l.results, 'No titles from this list match right now.')];
}

function reviewItem(r, withTitle) {
  const body = h('p', {}, r.body);
  const hidden = r.spoiler && !r.mine
    ? h('details', {}, h('summary', {}, 'Contains spoilers. Show review'), body) : body;
  const content = h('div', {},
    withTitle && h('a', { href: link(r) }, r.title),
    h('div', {}, h('span', { class: 'stars', 'aria-label': `${r.rating} out of 5` }, '★'.repeat(r.rating) + '☆'.repeat(5 - r.rating)), ` ${r.name}`),
    hidden,
    r.hidden ? h('small', { class: 'tag' }, 'Hidden by a moderator. Only you can see it.') : null,
    r.mine && !r.hidden ? h('button', { class: 'plain', onclick: act(async () => {
      if (confirm('Delete your review?')) await api('/api/reviews/' + r.id, 'DELETE');
    }) }, 'Delete') : null,
    !r.mine && config.user ? (r.reported ? h('small', {}, 'Reported. A moderator will check it.')
      : h('button', { class: 'plain', onclick: act(async () => {
        const reason = prompt('Why are you reporting this review?');
        if (reason !== null) await api(`/api/reviews/${r.id}/report`, 'POST', { reason });
      }) }, 'Report review')) : null);
  return withTitle ? h('li', { class: 'review' }, poster(r, 'w92'), content) : h('li', {}, content);
}
const reviewList = (list, withTitle, empty) => list.length
  ? h('ul', { class: 'reviews' }, list.map(r => reviewItem(r, withTitle))) : h('p', { class: 'muted' }, empty);

async function title(_, type, id) {
  const t = await api(`/api/title/${type}/${id}`);
  const ref = { type: t.type, tmdbId: t.id };
  const mark = (status, label) => h('button', { class: t.status === status ? 'on' : 'ghost', 'aria-pressed': String(t.status === status),
    onclick: act(() => api('/api/library', 'PUT', { ...ref, status: t.status === status ? null : status })) }, label);
  const own = t.reviews.find(r => r.mine);
  const error = h('p', { class: 'warn', role: 'alert', hidden: true });
  const write = h('form', { class: 'write', onsubmit: async e => {
    e.preventDefault();
    const f = new FormData(e.target);
    try {
      await api('/api/reviews', 'POST', { ...ref, rating: Number(f.get('rating')), body: f.get('body'), spoiler: f.has('spoiler') });
      render();
    } catch (err) { error.textContent = err.message; error.hidden = false; }
  } },
    select('rating', 'Rating', [['', 'Your rating'], ...[5, 4, 3, 2, 1].map(n => [String(n), `${n} ★`])], own ? String(own.rating) : ''),
    h('textarea', { name: 'body', rows: 4, maxlength: 2000, required: true, placeholder: 'What did you think?', 'aria-label': 'Review' }, own?.body),
    h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'spoiler', checked: Boolean(own?.spoiler) }), 'Contains spoilers'),
    h('button', {}, own ? 'Update review' : 'Post review'), error);

  return [h('div', { class: 'columns' },
    h('div', {},
      h('article', { class: 'adapt' }, poster(t), h('div', {},
        h('h1', {}, t.title),
        t.book ? h('p', { class: 'origin' }, '📖 Based on the book ', h('a', { href: '#/novel?q=' + encodeURIComponent(t.book) }, t.book)) : null,
        h('p', { class: 'muted' }, [t.year, langName(t.language), t.runtime && `${t.runtime} min`, t.seasons && `${t.seasons} season(s)`, t.score && `TMDB ★ ${t.score}`].filter(Boolean).join(' · ')),
        h('p', { class: 'muted' }, t.genres.join(', ')),
        h('p', {}, t.overview || 'No description yet.'),
        t.directors.length ? h('p', {}, h('strong', {}, type === 'tv' ? 'Created by: ' : 'Director: '), t.directors.join(', ')) : null,
        h('p', {}, h('strong', {}, 'Streaming in India: '), t.watch.names.join(', ') || 'No information',
          t.watch.link && [' ', h('a', { href: t.watch.link, target: '_blank', rel: 'noopener' }, 'Details')]),
        h('div', { class: 'actions' }, config.user && [mark('want', 'Watchlist'), mark('watched', 'Watched')],
          t.trailer && h('a', { href: t.trailer, target: '_blank', rel: 'noopener' }, 'Watch trailer')))),
      h('h2', {}, 'Cast'),
      t.cast.length ? h('div', { class: 'cast' }, t.cast.map(c => h('figure', {},
        image(c.photo, 'w185', ''),
        h('figcaption', {}, h('strong', {}, c.name), h('small', {}, c.role || ''))))) : h('p', { class: 'muted' }, 'Not listed.'),
      h('h2', {}, 'Similar Indian titles'), grid(t.similar)),
    h('aside', {}, h('h2', {}, 'Reviews'), config.user ? write : needSignIn('write a review'), reviewList(t.reviews, false, 'No reviews yet. Write the first one.')))];
}

async function dashboard() {
  if (!config.user) return [h('h1', {}, 'Your dashboard'), needSignIn('see your dashboard')];
  const d = await api('/api/dashboard');
  const watched = d.library.filter(x => x.status === 'watched');
  const want = d.library.filter(x => x.status === 'want');
  const average = d.mine.length ? (d.mine.reduce((s, r) => s + r.rating, 0) / d.mine.length).toFixed(1) : '–';
  const counts = {};
  for (const x of watched) counts[x.language] = (counts[x.language] || 0) + 1;
  const max = Math.max(1, ...Object.values(counts));
  const stat = (n, label) => h('div', { class: 'stat' }, h('b', {}, String(n)), label);
  return [h('h1', {}, 'Your dashboard'),
    h('p', { class: 'muted' }, `Signed in as ${config.user.name}.`),
    h('div', { class: 'columns' },
      h('div', {},
        h('div', { class: 'stats' }, stat(watched.length, 'Watched'), stat(want.length, 'On watchlist'), stat(d.mine.length, 'Reviews'), stat(average, 'Average rating')),
        h('h2', {}, 'Watched by language'),
        watched.length ? Object.entries(counts).sort((a, b) => b[1] - a[1]).map(([code, n]) => {
          const meter = h('meter', { min: 0, max, value: n });
          return h('div', { class: 'row' }, h('span', {}, langName(code) || 'Unknown'), meter, h('span', {}, String(n)));
        }) : h('p', { class: 'muted' }, 'Mark titles as watched to see your mix.'),
        h('h2', {}, 'Watchlist'), grid(want, 'Your watchlist is empty.'),
        h('h2', {}, 'Watched'), grid(watched, 'Nothing marked as watched yet.'),
        h('h2', {}, 'Your reviews'), reviewList(d.mine, true, 'You have not reviewed anything yet.'),
        h('h2', {}, 'Your suggestions'), d.suggestions.length
          ? h('ul', {}, d.suggestions.map(x => h('li', {}, `${x.book} → ${x.title}: ${x.status}`)))
          : h('p', { class: 'muted' }, 'Suggest adaptations from the Book to screen page.')),
      h('aside', {},
        h('h2', {}, 'Community favourites'),
        d.top.length ? h('ol', {}, d.top.map(x => h('li', {}, h('a', { href: link(x) }, x.title), ` ★ ${x.average} (${x.count})`))) : h('p', { class: 'muted' }, 'No ratings yet.'),
        h('h2', {}, 'Latest reviews'), reviewList(d.latest, true, 'No reviews yet.')))];
}

async function admin() {
  const d = await api('/api/admin');
  const button = (label, path, action, style) => h('button', { class: style, onclick: act(() => api(path, 'POST', { action })) }, label);
  return [h('h1', {}, 'Moderation'),
    h('h2', {}, 'Reported reviews'),
    d.reports.length ? d.reports.map(r => h('div', { class: 'queue' },
      h('strong', {}, `${r.title} — by ${r.name}`), h('p', {}, r.body),
      h('p', { class: 'muted' }, `${r.count} report(s): ${r.reasons}`),
      h('div', { class: 'actions' }, button('Hide review', `/api/admin/reviews/${r.id}`, 'hide'),
        button('Keep it', `/api/admin/reviews/${r.id}`, 'keep', 'ghost')))) : h('p', { class: 'muted' }, 'Nothing reported.'),
    h('h2', {}, 'Suggested adaptations'),
    d.suggestions.length ? d.suggestions.map(x => h('div', { class: 'queue' },
      h('strong', {}, `${x.book} → `), h('a', { href: link(x) }, `${x.title} (${x.year || '?'})`),
      h('p', { class: 'muted' }, x.note || 'No note.'),
      h('div', { class: 'actions' }, button('Approve', `/api/admin/suggestions/${x.id}`, 'approve'),
        button('Reject', `/api/admin/suggestions/${x.id}`, 'reject', 'ghost')))) : h('p', { class: 'muted' }, 'No suggestions waiting.')];
}

function showAccount() {
  const box = document.getElementById('account');
  document.getElementById('adminlink').hidden = !config.user?.admin;
  if (config.user) {
    box.replaceChildren(h('span', { class: 'who' }, config.user.name), h('button', { class: 'glass', onclick: async () => {
      try { await api('/api/auth/logout', 'POST'); } catch (e) { return alert(e.message); }
      window.google?.accounts.id.disableAutoSelect();
      await refresh();
      render();
    } }, 'Log out'));
  } else {
    box.replaceChildren(h('a', { class: 'button glass', href: '#/login' }, 'Log in'),
      h('a', { class: 'button register', href: '#/register' }, 'Register'));
  }
}

async function refresh() {
  try { config = await api('/api/config'); } catch {}
  showAccount();
}

// ---------- login, registration, password reset ----------
let returnTo = '#/';
async function signedIn() {
  await refresh();
  location.hash = returnTo;
}

function field(label, attrs) {
  const input = h('input', { required: true, ...attrs });
  if (attrs.type !== 'password') return h('label', { class: 'field' }, h('span', {}, label), input);
  const toggle = h('button', { type: 'button', class: 'reveal', 'aria-pressed': 'false', 'aria-label': `Show ${label.toLowerCase()}`, onclick: () => {
    const show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    toggle.textContent = show ? 'Hide' : 'Show';
    toggle.setAttribute('aria-pressed', String(show));
    toggle.setAttribute('aria-label', `${show ? 'Hide' : 'Show'} ${label.toLowerCase()}`);
  } }, 'Show');
  const id = 'f-' + attrs.name;
  input.id = id;
  return h('div', { class: 'field' }, h('label', { for: id }, label), h('div', { class: 'password' }, input, toggle));
}

function authForm(button, fields, submit, ...extra) {
  const message = h('p', { class: 'warn', role: 'alert', hidden: true });
  const send = h('button', { class: 'wide' }, button);
  return h('form', { class: 'authform', onsubmit: async e => {
    e.preventDefault();
    message.hidden = true;
    send.disabled = true;
    try { await submit(Object.fromEntries(new FormData(e.target)), message); }
    catch (err) { message.className = 'warn'; message.textContent = err.message; message.hidden = false; }
    send.disabled = false;
  } }, fields, extra, message, send);
}

function drawGoogle() {
  const box = document.getElementById('google');
  if (!box || !window.google?.accounts) return;
  google.accounts.id.initialize({ client_id: config.googleClientId, callback: async ({ credential }) => {
    try { await api('/api/auth/google', 'POST', { credential }); await signedIn(); } catch (e) { alert(e.message); }
  } });
  box.replaceChildren();
  google.accounts.id.renderButton(box, { size: 'large', width: 280, text: 'continue_with',
    theme: document.documentElement.dataset.theme === 'dark' ? 'filled_black' : 'outline' });
}
function googleBlock() {
  if (!config.googleClientId) return null;
  if (window.google?.accounts) setTimeout(drawGoogle);
  else if (!document.getElementById('gsi'))
    document.head.append(h('script', { id: 'gsi', src: 'https://accounts.google.com/gsi/client', async: true, onload: drawGoogle }));
  return [h('p', { class: 'or' }, 'or'), h('div', { id: 'google' })];
}
document.addEventListener('themechange', drawGoogle);

function authPage(heading, intro, tab, ...content) {
  const tabLink = (name, label) => h('a', { href: '#/' + name, 'aria-current': tab === name ? 'page' : null }, label);
  return h('div', { class: 'auth' },
    h('div', { class: 'authart' }, h('img', { src: '/static/logo.svg', alt: '', width: 96, height: 96 }),
      h('h2', {}, 'Every story has a next scene.'),
      h('p', {}, 'Save a watchlist, rate what you see and share the adaptations you know.')),
    h('div', { class: 'authbox' },
      tab ? h('nav', { class: 'tabs', 'aria-label': 'Account' }, tabLink('login', 'Log in'), tabLink('register', 'Register')) : null,
      h('h1', {}, heading), h('p', { class: 'muted' }, intro), content));
}
const signedInNotice = () => [h('h1', {}, 'You are logged in'), h('p', {}, h('a', { href: '#/' }, 'Go to Discover'))];
const emailField = () => field('Email', { name: 'email', type: 'email', autocomplete: 'email', maxlength: 254, placeholder: 'you@example.com' });
const passwordField = (label, name, auto) => field(label, { name, type: 'password', autocomplete: auto, maxlength: 128, minlength: auto === 'new-password' ? 8 : null });

async function login() {
  if (config.user) return signedInNotice();
  return authPage('Welcome back', 'Log in to your Chitrakatha account.', 'login',
    authForm('Log in', [emailField(), passwordField('Password', 'password', 'current-password')],
      async data => { await api('/api/auth/login', 'POST', data); await signedIn(); },
      h('a', { class: 'forgot', href: '#/forgot' }, 'Forgot password?')),
    googleBlock(),
    h('p', { class: 'switch' }, 'New here? ', h('a', { href: '#/register' }, 'Create an account')));
}

async function register() {
  if (config.user) return signedInNotice();
  return authPage('Create your account', 'It takes less than a minute.', 'register',
    authForm('Register', [
      field('Display name (shown on reviews)', { name: 'name', required: false, maxlength: 40, autocomplete: 'nickname' }),
      emailField(),
      passwordField('Password', 'password', 'new-password'),
      passwordField('Confirm password', 'confirm', 'new-password'),
    ], async ({ confirm: again, ...data }) => {
      if (again !== data.password) throw new Error('The two passwords do not match.');
      await api('/api/auth/register', 'POST', data);
      await signedIn();
    }),
    googleBlock(),
    h('p', { class: 'switch' }, 'Already have an account? ', h('a', { href: '#/login' }, 'Log in')));
}

async function forgot() {
  return authPage('Forgot password?', 'Enter your email and we will send a reset link.', null,
    authForm('Send reset link', [emailField()], async (data, message) => {
      await api('/api/auth/forgot', 'POST', data);
      message.className = 'success';
      message.textContent = 'If an account exists for that email, a reset link is on its way. It works for 30 minutes.'
        + (config.emailReady ? '' : ' (Email is not set up: on a local test server the link is printed in the terminal.)');
      message.hidden = false;
    }),
    h('p', { class: 'switch' }, h('a', { href: '#/login' }, '← Back to log in')));
}

async function reset(p) {
  return authPage('Choose a new password', 'Use at least 8 characters.', null,
    authForm('Save password', [passwordField('New password', 'password', 'new-password'), passwordField('Confirm password', 'confirm', 'new-password')],
      async (data, message) => {
        if (data.confirm !== data.password) throw new Error('The two passwords do not match.');
        await api('/api/auth/reset', 'POST', { token: p.get('token'), password: data.password });
        await refresh();
        message.className = 'success';
        message.textContent = 'Password saved. You can log in now.';
        message.hidden = false;
      }),
    h('p', { class: 'switch' }, h('a', { href: '#/login' }, 'Go to log in'), ' · ', h('a', { href: '#/forgot' }, 'Request a new link')));
}

let latestRender = 0;
async function render() {
  const mine = ++latestRender;
  const [path, query] = location.hash.slice(2).split('?');
  const [name, a, b] = (path || '').split('/');
  const auth = { login, register, forgot, reset };
  const page = { '': home, novel, lists, title, dashboard, admin, ...auth }[name] || home;
  const isAuth = Object.hasOwn(auth, name || '');
  if (!isAuth) returnTo = location.hash || '#/';
  for (const el of document.querySelectorAll('[data-nav]'))
    el.toggleAttribute('aria-current', el.dataset.nav === (name || 'home'));
  app.replaceChildren(h('p', { class: 'muted' }, 'Loading…'));
  let content;
  try {
    if (!config.ready && !isAuth) throw new Error('Add your TMDB key to the .env file and restart the server.');
    content = await page(new URLSearchParams(query), a, b);
  } catch (e) { content = [h('p', { class: 'warn', role: 'alert' }, e.message)]; }
  if (mine === latestRender) app.replaceChildren(...[content].flat(2).filter(Boolean));
}

addEventListener('hashchange', () => { render(); scrollTo(0, 0); });
refresh().then(render);
