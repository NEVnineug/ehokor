/* Ехокор — site interactions. No dependencies. */
(() => {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const root = document.documentElement;
  const ROOT = root.dataset.root || '/';
  const PORTABLE = root.dataset.portable === '1';
  /* Where form submissions go. Set data-form-endpoint on <html> (e.g. a CF7/Telegram/CRM webhook).
     While empty, forms work in demo mode and say so honestly. */
  const ENDPOINT = root.dataset.formEndpoint || '';
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ---------------- header state ---------------- */
  const header = $('#header');
  const mbar = $('#mbar');
  let lastY = 0;
  const onScroll = () => {
    const y = scrollY;
    header && header.classList.toggle('is-scrolled', y > 8);
    if (mbar) mbar.classList.toggle('is-visible', y > 480);
    lastY = y;
  };
  addEventListener('scroll', onScroll, { passive: true });
  onScroll();

  /* ---------------- mega menus ---------------- */
  const triggers = $$('.nav__link[aria-controls]');
  let openMega = null, closeTimer = null;
  const setMega = (btn, open) => {
    const panel = document.getElementById(btn.getAttribute('aria-controls'));
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    panel.classList.toggle('is-open', open);
    openMega = open ? btn : (openMega === btn ? null : openMega);
  };
  const closeAllMega = () => triggers.forEach(b => setMega(b, false));
  const canHover = matchMedia('(hover: hover) and (pointer: fine)').matches;
  triggers.forEach(btn => {
    const panel = document.getElementById(btn.getAttribute('aria-controls'));
    btn.addEventListener('click', () => {
      const willOpen = btn.getAttribute('aria-expanded') !== 'true';
      closeAllMega();
      if (willOpen) setMega(btn, true);
    });
    if (canHover) {
      const enter = () => { clearTimeout(closeTimer); if (openMega !== btn) { closeAllMega(); setMega(btn, true); } };
      const leave = () => { clearTimeout(closeTimer); closeTimer = setTimeout(() => setMega(btn, false), 180); };
      btn.addEventListener('mouseenter', () => { clearTimeout(closeTimer); closeTimer = setTimeout(enter, openMega ? 0 : 120); });
      btn.addEventListener('mouseleave', leave);
      panel.addEventListener('mouseenter', () => clearTimeout(closeTimer));
      panel.addEventListener('mouseleave', leave);
    }
  });
  document.addEventListener('click', e => { if (openMega && !e.target.closest('.mega, .nav__link')) closeAllMega(); });
  // directions tabs inside mega
  $$('.mega__tab[data-tab]').forEach(tab => {
    const activate = () => {
      $$('.mega__tab', tab.parentElement).forEach(t => t.classList.toggle('is-active', t === tab));
      const wrap = tab.closest('.mega__inner');
      $$('.mega__panel', wrap).forEach(p => p.classList.toggle('is-active', p.id === tab.dataset.tab));
    };
    tab.addEventListener('mouseenter', activate);
    tab.addEventListener('focus', activate);
  });

  /* ---------------- dialogs (modals + drawer) ---------------- */
  let active = null, lastFocus = null;
  const focusables = el => $$('a[href],button:not([disabled]),input:not([type=hidden]),select,textarea,[tabindex]:not([tabindex="-1"])', el).filter(x => x.offsetParent !== null);
  const openDialog = (id, opener) => {
    const el = document.getElementById(id);
    if (!el) return;
    if (active) closeDialog(false);
    closeAllMega();
    lastFocus = opener || document.activeElement;
    el.classList.add('is-open');
    el.setAttribute('aria-hidden', 'false');
    document.body.style.overflow = 'hidden';
    active = el;
    // context (which service / doctor the visitor came from)
    const ctx = opener && opener.dataset ? opener.dataset.ctx : '';
    const tag = $('[data-ctx]:not(button)', el);
    if (tag && !tag.matches('[data-open]')) { tag.textContent = ctx || ''; tag.hidden = !ctx; }
    $$('input[name=context]', el).forEach(i => (i.value = ctx || ''));
    if (ctx) {
      const sel = $('select[name=direction]', el);
      if (sel) { const opt = Array.from(sel.options).find(o => ctx.includes(o.text)); sel.value = opt ? opt.value || opt.text : ''; }
    }
    // reset a previously sent form so it can be used again
    $$('form.is-sent', el).forEach(f => { f.classList.remove('is-sent'); f.reset(); });
    const first = id === 'search' ? $('[data-search-input]', el) : (focusables(el).find(x => x.matches('input,select,textarea')) || focusables(el)[0]);
    setTimeout(() => first && first.focus(), 30);
    if (id === 'search') initSearch();
  };
  const closeDialog = (restore = true) => {
    if (!active) return;
    active.classList.remove('is-open');
    active.setAttribute('aria-hidden', 'true');
    document.body.style.overflow = '';
    active = null;
    if (restore && lastFocus && lastFocus.focus) lastFocus.focus();
  };
  document.addEventListener('click', e => {
    const o = e.target.closest('[data-open]');
    if (o) { e.preventDefault(); openDialog(o.dataset.open, o); return; }
    if (e.target.closest('[data-close]') && active) { e.preventDefault(); closeDialog(); }
    if (active && active.id === 'drawer' && e.target.closest('.drawer a[href]')) closeDialog(false);
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') { if (active) closeDialog(); else closeAllMega(); }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); openDialog('search'); }
    if (e.key === 'Tab' && active) {
      const f = focusables(active.querySelector('[role=dialog]') || active);
      if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  });

  /* ---------------- search ---------------- */
  let index = null, loading = null;
  const resultsEl = $('[data-search-results]');
  const input = $('[data-search-input]');
  const norm = s => (s || '').toLowerCase().replace(/[’'ʼ`]/g, '').replace(/ё/g, 'е');
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const hl = (t, q) => { const i = norm(t).indexOf(q); return i < 0 ? esc(t) : esc(t.slice(0, i)) + '<mark>' + esc(t.slice(i, i + q.length)) + '</mark>' + esc(t.slice(i + q.length)); };
  const href = u => (PORTABLE ? ROOT + u : u);
  const ICON = { 'Напрямки': 'i-steth', 'Що лікуємо': 'i-heart', 'Діагностика': 'i-wave', 'УЗД': 'i-pulse', 'Лікарі': 'i-user', 'Чекапи': 'i-shield', 'Статті': 'i-info', 'Сторінки': 'i-file' };
  const SUGGEST = ['Кардіолог', 'Невролог', 'ЕЕГ', 'Полісомнографія', 'УЗД щитоподібної', 'Холтер', 'Чекап', 'Апное'];
  function initSearch() {
    if (index || loading) { render(); return; }
    resultsEl.innerHTML = '<p class="search__empty">Завантаження…</p>';
    loading = fetch(ROOT + 'search-index.json').then(r => r.json()).then(d => { index = d; render(); })
      .catch(() => { resultsEl.innerHTML = '<p class="search__empty">Пошук тимчасово недоступний. Зателефонуйте: 098 881 4499</p>'; });
  }
  function render() {
    if (!index) return;
    const q = norm(input.value.trim());
    if (!q) {
      resultsEl.innerHTML = '<div class="search__group">Популярні запити</div><div class="chips" style="padding:4px 12px 12px">' +
        SUGGEST.map(s => `<button class="chip" type="button" data-suggest="${esc(s)}">${esc(s)}</button>`).join('') + '</div>';
      return;
    }
    const words = q.split(/\s+/);
    const scored = [];
    for (const it of index) {
      const t = norm(it.t), s = norm(it.s);
      let score = 0, ok = true;
      for (const w of words) {
        if (t.startsWith(w)) score += 6; else if (t.includes(' ' + w)) score += 4; else if (t.includes(w)) score += 3; else if (s.includes(w)) score += 1; else { ok = false; break; }
      }
      if (ok) { if (it.g === 'Напрямки' || it.g === 'Лікарі') score += 1; if (it.g === 'Статті') score -= 1; scored.push([score, it]); }
    }
    scored.sort((a, b) => b[0] - a[0]);
    const top = scored.slice(0, 24).map(x => x[1]);
    if (!top.length) {
      resultsEl.innerHTML = `<p class="search__empty">За запитом «${esc(input.value)}» нічого не знайдено.<br>Зателефонуйте — підкажемо: <a href="tel:+380988814499">098 881 4499</a></p>`;
      return;
    }
    const groups = {};
    top.forEach(it => (groups[it.g] = groups[it.g] || []).push(it));
    let html = '';
    for (const g in groups) {
      html += `<div class="search__group">${esc(g)}</div>`;
      html += groups[g].map(it => `<a class="search__item" role="option" href="${esc(href(it.u))}"><span class="ic"><svg class="icon"><use href="#${ICON[g] || 'i-file'}"/></svg></span><span><b>${hl(it.t, words[0])}</b>${it.s ? `<span>${esc(it.s)}</span>` : ''}</span></a>`).join('');
    }
    resultsEl.innerHTML = html;
    cursor = -1;
  }
  let cursor = -1;
  if (input) {
    input.addEventListener('input', render);
    input.addEventListener('keydown', e => {
      const items = $$('.search__item', resultsEl);
      if (!items.length) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        cursor = (cursor + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
        items.forEach((x, i) => x.classList.toggle('is-active', i === cursor));
        items[cursor].scrollIntoView({ block: 'nearest' });
      } else if (e.key === 'Enter') {
        e.preventDefault();
        (items[cursor] || items[0]).click();
      }
    });
    resultsEl.addEventListener('click', e => {
      const s = e.target.closest('[data-suggest]');
      if (s) { input.value = s.dataset.suggest; render(); input.focus(); }
    });
  }

  /* ---------------- forms ---------------- */
  const phoneOk = v => { const d = v.replace(/\D/g, ''); return /^(380\d{9}|0\d{9})$/.test(d); };
  $$('input[data-phone]').forEach(inp => {
    inp.addEventListener('focus', () => { if (!inp.value) inp.value = '+38 '; });
    inp.addEventListener('blur', () => { if (inp.value.trim() === '+38') inp.value = ''; });
    inp.addEventListener('input', () => {
      // strip our own "+38" prefix wherever the caret put the new digit, then normalise to 0XXXXXXXXX
      let raw = inp.value; const had = raw.includes('+38');
      if (had) raw = raw.replace('+38', '');
      let p = raw.replace(/\D/g, '');
      if (/^380/.test(p) && (!had || p.length > 10)) p = p.slice(2);
      if (p && p[0] !== '0') p = '0' + p;
      p = p.slice(0, 10);
      let out = '+38';
      if (p.length) out += ' (' + p.slice(0, 3);
      if (p.length > 3) out += ') ' + p.slice(3, 6);
      if (p.length > 6) out += '-' + p.slice(6, 8);
      if (p.length > 8) out += '-' + p.slice(8, 10);
      inp.value = out;
      inp.setSelectionRange(out.length, out.length);
      inp.closest('.field')?.classList.remove('is-invalid');
    });
  });
  $$('form[data-form]').forEach(form => {
    form.addEventListener('submit', async e => {
      e.preventDefault();
      let bad = null;
      $$('.field', form).forEach(f => {
        const i = $('input,textarea,select', f);
        if (!i) return;
        let ok = true;
        if (i.required && !i.value.trim()) ok = false;
        if (i.matches('[data-phone]') && (i.required || i.value.trim().length > 4) && !phoneOk(i.value)) ok = false;
        if (i.type === 'email' && i.value && !/^\S+@\S+\.\S+$/.test(i.value)) ok = false;
        f.classList.toggle('is-invalid', !ok);
        i.setAttribute('aria-invalid', ok ? 'false' : 'true');
        if (!ok && !bad) bad = i;
      });
      if (bad) { bad.focus(); return; }
      const btn = $('button[type=submit]', form);
      btn.disabled = true;
      const data = Object.fromEntries(new FormData(form).entries());
      data.page = location.pathname;
      const success = form.nextElementSibling && form.nextElementSibling.classList.contains('form-success') ? form.nextElementSibling : null;
      try {
        if (ENDPOINT) {
          const r = await fetch(ENDPOINT, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
          if (!r.ok) throw new Error('HTTP ' + r.status);
        } else if (success) {
          $('[data-success-title]', success).textContent = 'Демо-режим: заявку не надіслано';
          $('[data-success-text]', success).innerHTML = 'Форма ще не підключена до сервера клініки. Щоб записатися зараз, зателефонуйте: <a href="tel:+380988814499">098 881 4499</a> або <a href="tel:+380504305562">050 430 5562</a>.';
        }
        form.classList.add('is-sent');
        if (success) { success.setAttribute('tabindex', '-1'); success.focus(); }
      } catch (err) {
        alertBox(form, 'Не вдалося надіслати заявку. Спробуйте ще раз або зателефонуйте: 098 881 4499.');
      } finally { btn.disabled = false; }
    });
  });
  function alertBox(form, msg) {
    let a = $('.form__error', form);
    if (!a) { a = document.createElement('p'); a.className = 'field__err form__error'; a.style.display = 'block'; a.setAttribute('role', 'alert'); form.appendChild(a); }
    a.textContent = msg;
  }

  /* ---------------- carousels ---------------- */
  $$('[data-carousel-nav]').forEach(nav => {
    const track = document.getElementById(nav.dataset.carouselNav);
    if (!track) return;
    const [prev, next] = $$('button', nav);
    const step = () => { const c = track.firstElementChild; return c ? c.getBoundingClientRect().width + 20 : 300; };
    const update = () => {
      prev.disabled = track.scrollLeft <= 4;
      next.disabled = track.scrollLeft + track.clientWidth >= track.scrollWidth - 4;
    };
    prev.addEventListener('click', () => track.scrollBy({ left: -step() * Math.max(1, Math.floor(track.clientWidth / step())), behavior: reduce ? 'auto' : 'smooth' }));
    next.addEventListener('click', () => track.scrollBy({ left: step() * Math.max(1, Math.floor(track.clientWidth / step())), behavior: reduce ? 'auto' : 'smooth' }));
    track.addEventListener('scroll', update, { passive: true });
    track.addEventListener('keydown', e => {
      if (e.key === 'ArrowRight') { e.preventDefault(); next.click(); }
      if (e.key === 'ArrowLeft') { e.preventDefault(); prev.click(); }
    });
    new ResizeObserver(update).observe(track);
    update();
  });

  /* ---------------- FAQ ---------------- */
  $$('[data-faq-more]').forEach(b => b.addEventListener('click', () => {
    const faq = b.closest('.faq__more').previousElementSibling;
    $$('details.is-hidden', faq).forEach(d => d.classList.remove('is-hidden'));
    b.remove();
  }));

  /* ---------------- doctors filter ---------------- */
  const grid = $('[data-doc-grid]');
  if (grid) {
    const chips = $$('[data-doc-filter] .chip');
    const q = $('[data-doc-search]');
    const empty = $('[data-doc-empty]');
    let tag = '';
    const apply = () => {
      const s = norm(q.value.trim());
      let n = 0;
      $$('.doc', grid).forEach(d => {
        const ok = (!tag || d.dataset.tags.split('|').includes(tag)) && (!s || norm(d.dataset.name).includes(s));
        d.hidden = !ok; if (ok) n++;
      });
      empty.hidden = n > 0;
    };
    chips.forEach(c => c.addEventListener('click', () => {
      tag = c.dataset.tag;
      chips.forEach(x => x.setAttribute('aria-pressed', x === c ? 'true' : 'false'));
      apply();
    }));
    q.addEventListener('input', apply);
  }

  /* ---------------- prices search + nav ---------------- */
  const ps = $('[data-price-search]');
  if (ps) {
    const groups = $$('[data-pgroup]');
    const empty = $('[data-price-empty]');
    ps.addEventListener('input', () => {
      const s = norm(ps.value.trim());
      let any = 0;
      groups.forEach(g => {
        const title = norm($('h2', g).textContent);
        let n = 0;
        $$('tr[data-q]', g).forEach(tr => { const ok = !s || title.includes(s) || norm(tr.dataset.q).includes(s); tr.hidden = !ok; if (ok) n++; });
        $$('tr.sec', g).forEach(tr => (tr.hidden = !!s));
        g.hidden = n === 0; any += n;
      });
      empty.hidden = any > 0;
    });
  }
  const spy = (links, getTarget) => {
    if (!links.length || !('IntersectionObserver' in window)) return;
    const map = new Map();
    links.forEach(a => { const t = getTarget(a); if (t) map.set(t, a); });
    const io = new IntersectionObserver(entries => {
      entries.forEach(en => {
        if (en.isIntersecting) {
          links.forEach(l => l.classList.remove('is-active'));
          const a = map.get(en.target); a.classList.add('is-active');
          const bar = a.closest('.pnav, .subnav__list');
          if (bar && bar.scrollWidth > bar.clientWidth) bar.scrollTo({ left: a.offsetLeft - 16, behavior: reduce ? 'auto' : 'smooth' });
        }
      });
    }, { rootMargin: '-30% 0px -60% 0px' });
    map.forEach((_, t) => io.observe(t));
  };
  const byHash = a => { try { return document.getElementById(decodeURIComponent(a.hash.slice(1))); } catch { return null; } };
  spy($$('[data-pnav] a'), byHash);
  spy($$('.subnav a'), byHash);
  spy($$('.toc a'), byHash);

  /* ---------------- checkup package tabs ---------------- */
  $$('[data-ck] .seg').forEach(seg => {
    const tabs = $$('[role=tab]', seg);
    const select = t => {
      tabs.forEach(x => {
        const on = x === t;
        x.setAttribute('aria-selected', on ? 'true' : 'false');
        x.tabIndex = on ? 0 : -1;
        document.getElementById(x.getAttribute('aria-controls')).hidden = !on;
      });
    };
    tabs.forEach((t, i) => {
      t.addEventListener('click', () => select(t));
      t.addEventListener('keydown', e => {
        if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
          const n = tabs[(i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
          select(n); n.focus();
        }
      });
    });
  });

  /* ---------------- blog "show more" ---------------- */
  $$('[data-more]').forEach(b => b.addEventListener('click', () => {
    const hidden = $$('[data-more-list] > [hidden]');
    hidden.slice(0, +b.dataset.more).forEach(x => (x.hidden = false));
    if (hidden.length <= +b.dataset.more) b.remove();
  }));

  /* ---------------- YouTube: load on click ---------------- */
  document.addEventListener('click', e => {
    const b = e.target.closest('button.yt[data-yt]');
    if (!b) return;
    const f = document.createElement('iframe');
    f.src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(b.dataset.yt)}?autoplay=1&rel=0`;
    f.title = 'Відео медичного центру Ехокор';
    f.allow = 'accelerometer; autoplay; encrypted-media; gyroscope; picture-in-picture';
    f.allowFullscreen = true;
    const wrap = document.createElement('div');
    wrap.className = 'yt';
    wrap.appendChild(f);
    const fallback = document.createElement('a');
    fallback.href = 'https://www.youtube.com/watch?v=' + encodeURIComponent(b.dataset.yt);
    fallback.target = '_blank'; fallback.rel = 'noopener';
    fallback.textContent = 'Відкрити відео на YouTube';
    fallback.className = 'form__note';
    b.replaceWith(wrap);
    wrap.after(fallback);
  });

  /* ---------------- reveal on scroll ---------------- */
  const rev = $$('.reveal');
  if (!reduce && 'IntersectionObserver' in window) {
    const io = new IntersectionObserver(es => es.forEach(en => { if (en.isIntersecting) { en.target.classList.add('is-in'); io.unobserve(en.target); } }), { rootMargin: '0px 0px -8% 0px' });
    rev.forEach((el, i) => { el.style.transitionDelay = (i % 4) * 60 + 'ms'; io.observe(el); });
  } else rev.forEach(el => el.classList.add('is-in'));
})();
