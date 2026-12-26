/* Aadhi Store Kit runtime: a complete online store rendered from window.STORE_SPEC.
   Catalogue, filters, product pages, wishlist, cart, coupons, GST, checkout with demo payments,
   order history and an admin back office. Data stays in the browser (localStorage).
   No network calls and no external resources. */
(function () {
  'use strict';
  var SPEC = window.STORE_SPEC || {title: 'Store', products: [], categories: []};
  var KEY = 'aadhi-store:' + (SPEC.id || 'store') + ':';
  var CURRENCY = SPEC.currency || 'INR';
  var STATUSES = ['Placed', 'Packed', 'Shipped', 'Delivered', 'Cancelled'];
  var STATES = ['Andhra Pradesh', 'Assam', 'Bihar', 'Chhattisgarh', 'Delhi', 'Goa', 'Gujarat', 'Haryana', 'Himachal Pradesh', 'Jharkhand',
    'Karnataka', 'Kerala', 'Madhya Pradesh', 'Maharashtra', 'Odisha', 'Puducherry', 'Punjab', 'Rajasthan', 'Tamil Nadu', 'Telangana',
    'Uttar Pradesh', 'Uttarakhand', 'West Bengal', 'Other'];
  var ui = {q: '', category: '', sort: 'popular', min: '', max: '', inStock: false, coupon: ''};

  /* ------------------------------------------------------------------ helpers */
  function $(sel, root) { return (root || document).querySelector(sel); }
  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (k === 'text') node.textContent = v;
      else if (k === 'class') node.className = v;
      else if (k.slice(0, 2) === 'on') node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v === true ? '' : v);
    });
    (children || []).forEach(function (c) {
      if (c === null || c === undefined || c === false) return;
      node.appendChild(typeof c === 'string' || typeof c === 'number' ? document.createTextNode(String(c)) : c);
    });
    return node;
  }
  var moneyFmt;
  try { moneyFmt = new Intl.NumberFormat(CURRENCY === 'INR' ? 'en-IN' : undefined, {style: 'currency', currency: CURRENCY, maximumFractionDigits: 2, minimumFractionDigits: 0}); }
  catch (e) { moneyFmt = new Intl.NumberFormat(undefined, {maximumFractionDigits: 2}); }
  function money(v) { return moneyFmt.format(Math.round((Number(v) || 0) * 100) / 100); }
  function hue(text) { var h = 0; String(text).split('').forEach(function (c) { h = (h * 31 + c.charCodeAt(0)) % 360; }); return h; }
  function uid() { return Date.now().toString(36).toUpperCase() + Math.random().toString(36).slice(2, 5).toUpperCase(); }
  function when(ts) { return new Date(ts).toLocaleString(undefined, {day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit'}); }
  function initials(name) { return String(name).split(/\s+/).filter(Boolean).slice(0, 2).map(function (w) { return w[0]; }).join('').toUpperCase(); }

  /* ------------------------------------------------------------------ storage */
  function load(name, fallback) {
    try { var raw = localStorage.getItem(KEY + name); if (raw) return JSON.parse(raw); } catch (e) { /* use fallback */ }
    return fallback;
  }
  function save(name, value) { try { localStorage.setItem(KEY + name, JSON.stringify(value)); } catch (e) { toast('Could not save in this browser'); } }
  // The published catalogue wins over the copy kept in this browser: when the store is republished
  // (new products, prices or categories), reseed it, keeping products added in this browser's admin.
  function catalogueVersion() {
    var text = JSON.stringify([SPEC.products, SPEC.categories]), h = 0;
    for (var i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) | 0;
    return String(h);
  }
  function catalogue() {
    var seeded = SPEC.products.map(function (p, i) { return Object.assign({added: i}, p); });
    var kept = load('products', null);
    if (kept && load('catalogue', null) === catalogueVersion()) return kept;
    var ids = {};
    seeded.forEach(function (p) { ids[p.id] = true; });
    (kept || []).forEach(function (p) { if (!ids[p.id] && p.added > 1e12) seeded.unshift(p); });
    save('products', seeded);
    save('catalogue', catalogueVersion());
    return seeded;
  }
  var db = {
    products: catalogue(),
    cart: load('cart', []),
    wish: load('wish', []),
    orders: load('orders', null) || seedOrders(),
    customer: load('customer', {})
  };
  function persist() { save('products', db.products); save('cart', db.cart); save('wish', db.wish); save('orders', db.orders); save('customer', db.customer); }
  function product(id) { for (var i = 0; i < db.products.length; i++) if (db.products[i].id === id) return db.products[i]; return null; }

  function seedOrders() {
    var names = ['Priya Sharma', 'Arjun Mehta', 'Kavya Nair', 'Rahul Verma', 'Ananya Iyer', 'Vikram Singh'];
    var cities = ['Bengaluru', 'Mumbai', 'Kochi', 'Pune', 'Chennai', 'Delhi'];
    var out = [];
    var list = SPEC.products || [];
    for (var i = 0; i < Math.min(6, list.length); i++) {
      var a = list[i % list.length], b = list[(i * 3 + 1) % list.length];
      var lines = [{id: a.id, name: a.name, price: a.price, gst: a.gst || 0, qty: 1 + (i % 2)}];
      if (b.id !== a.id) lines.push({id: b.id, name: b.name, price: b.price, gst: b.gst || 0, qty: 1});
      var t = totals(lines, null);
      out.push({id: 'DEMO' + (1001 + i), at: Date.now() - (i + 1) * 86400000 * 2, status: STATUSES[Math.min(i, 3)], lines: lines,
        totals: t, payment: ['UPI', 'Card', 'Cash on delivery'][i % 3], demo: true,
        customer: {name: names[i], phone: '98' + String(40000000 + i * 1234567).slice(0, 8), email: names[i].split(' ')[0].toLowerCase() + '@example.com',
          address: (12 + i) + ' MG Road', city: cities[i], state: 'Karnataka', pin: '5600' + (10 + i)}});
    }
    return out;
  }

  /* ------------------------------------------------------------------ pricing */
  function coupon(code, subtotal) {
    if (!code) return null;
    var c = (SPEC.coupons || []).filter(function (x) { return x.code === code; })[0];
    if (!c) return {error: 'That coupon code is not valid.'};
    if (subtotal < (c.min || 0)) return {error: 'Add ' + money(c.min - subtotal) + ' more to use ' + c.code + '.'};
    return c;
  }
  function totals(lines, code) {
    var subtotal = 0, gst = 0, items = 0;
    lines.forEach(function (l) { var line = l.price * l.qty; subtotal += line; items += l.qty; gst += line * (l.gst || 0) / (100 + (l.gst || 0)); });
    var c = coupon(code, subtotal);
    var discount = c && !c.error ? Math.round(subtotal * c.percent) / 100 : 0;
    var ship = SPEC.shipping || {};
    var shipping = items === 0 || (ship.free_above && subtotal - discount >= ship.free_above) ? 0 : (ship.fee || 0);
    var ratio = subtotal ? (subtotal - discount) / subtotal : 1;
    return {items: items, subtotal: subtotal, discount: discount, gst: Math.round(gst * ratio * 100) / 100, shipping: shipping,
      total: Math.round((subtotal - discount + shipping) * 100) / 100, coupon: c && !c.error ? c.code : null, couponError: c && c.error};
  }
  function cartLines() {
    return db.cart.map(function (l) { var p = product(l.id); return p ? {id: p.id, name: p.name, price: p.price, gst: p.gst || 0, qty: l.qty, variant: l.variant, stock: p.stock} : null; })
      .filter(Boolean);
  }

  /* ------------------------------------------------------------------ picture */
  function picture(p, size) {
    var h = hue(p.category + p.name);
    var svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">' +
      '<stop offset="0" stop-color="hsl(' + h + ',70%,62%)"/><stop offset="1" stop-color="hsl(' + ((h + 40) % 360) + ',70%,42%)"/></linearGradient></defs>' +
      '<rect width="400" height="300" fill="url(#g)"/><circle cx="320" cy="60" r="90" fill="rgba(255,255,255,.12)"/><circle cx="60" cy="260" r="70" fill="rgba(255,255,255,.1)"/>' +
      '<text x="200" y="170" text-anchor="middle" font-family="system-ui,sans-serif" font-size="96" font-weight="700" fill="rgba(255,255,255,.92)">' +
      initials(p.name).replace(/[<&>]/g, '') + '</text></svg>';
    return el('img', {class: 'st-pic' + (size ? ' st-pic-' + size : ''), alt: p.name, src: 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg), loading: 'lazy'});
  }
  function stars(r) { var n = Math.round(Number(r) || 0); return el('span', {class: 'st-stars', 'aria-label': 'Rated ' + r + ' of 5'}, ['★★★★★'.slice(0, n), el('span', {class: 'st-stars-off', text: '★★★★★'.slice(0, 5 - n)}), ' ' + (Number(r) || 0).toFixed(1)]); }
  function priceTag(p) {
    var off = p.mrp && p.mrp > p.price ? Math.round((1 - p.price / p.mrp) * 100) : 0;
    return el('div', {class: 'st-price'}, [el('strong', {text: money(p.price)}), off ? el('s', {text: money(p.mrp)}) : null, off ? el('span', {class: 'st-off', text: off + '% off'}) : null]);
  }
  function stockNote(p) {
    if (p.stock <= 0) return el('span', {class: 'st-stock', 'data-tone': 'out', text: 'Out of stock'});
    if (p.stock <= 5) return el('span', {class: 'st-stock', 'data-tone': 'low', text: 'Only ' + p.stock + ' left'});
    return el('span', {class: 'st-stock', 'data-tone': 'ok', text: 'In stock'});
  }

  /* ------------------------------------------------------------------ shell */
  var main, cartCount, wishCount, live;
  function shell() {
    document.documentElement.style.setProperty('--accent', (SPEC.theme && SPEC.theme.accent) || '#4f46e5');
    var theme = load('theme', null);
    if (theme) document.documentElement.dataset.theme = theme;
    document.body.textContent = '';
    cartCount = el('span', {class: 'st-count', 'aria-label': 'items in cart', text: '0'});
    wishCount = el('span', {class: 'st-count', 'aria-label': 'saved items', text: '0'});
    var search = el('input', {type: 'search', placeholder: 'Search products', 'aria-label': 'Search products', value: ui.q,
      oninput: function (e) { ui.q = e.target.value; if (route().name !== 'shop') location.hash = '#/shop'; else render(); }});
    var header = el('header', {class: 'st-header'}, [
      el('a', {class: 'st-brand', href: '#/shop'}, [el('span', {class: 'st-logo', text: initials(SPEC.title)}), el('span', {text: SPEC.title})]),
      el('form', {class: 'st-search', role: 'search', onsubmit: function (e) { e.preventDefault(); location.hash = '#/shop'; }}, [search]),
      el('nav', {class: 'st-nav', 'aria-label': 'Store'}, [
        el('a', {href: '#/shop', 'data-nav': 'shop', text: 'Shop'}),
        el('a', {href: '#/orders', 'data-nav': 'orders', text: 'Orders'}),
        el('a', {href: '#/admin', 'data-nav': 'admin', text: 'Admin'}),
        el('a', {href: '#/wishlist', 'data-nav': 'wishlist', class: 'st-icon-link', 'aria-label': 'Wishlist'}, ['♡ ', wishCount]),
        el('button', {type: 'button', class: 'st-cart-btn', 'aria-label': 'Open cart', onclick: openCart}, ['🛒 ', cartCount]),
        el('button', {type: 'button', class: 'st-ghost st-theme', 'aria-label': 'Switch light or dark theme', text: isDark() ? 'Light' : 'Dark', onclick: function (e) {
          var next = isDark() ? 'light' : 'dark';
          document.documentElement.dataset.theme = next; save('theme', next);
          e.currentTarget.textContent = isDark() ? 'Light' : 'Dark';
        }})
      ])
    ]);
    main = el('main', {id: 'main', tabindex: '-1'});
    live = el('div', {class: 'st-toast', role: 'status', 'aria-live': 'polite'});
    var foot = el('footer', {class: 'st-footer'}, [
      el('div', {}, [el('strong', {text: SPEC.title}), el('p', {text: SPEC.tagline || ''})]),
      el('div', {}, [el('strong', {text: 'Contact'}), el('p', {text: [SPEC.contact && SPEC.contact.email, SPEC.contact && SPEC.contact.phone, SPEC.contact && SPEC.contact.address].filter(Boolean).join(' · ') || '—'})]),
      el('div', {}, [el('strong', {text: 'Policies'}), el('p', {text: [(SPEC.policies || {}).returns, (SPEC.policies || {}).shipping].filter(Boolean).join(' ') || ('Delivery in ' + ((SPEC.shipping || {}).days || '3-5 business days') + '.')})]),
      el('p', {class: 'st-demo-note', text: 'Payments in this store are a demo: no money is charged.'})
    ]);
    document.body.append(el('a', {class: 'st-skip', href: '#main', text: 'Skip to content'}), header, main, foot, live);
  }
  function isDark() {
    var t = document.documentElement.dataset.theme;
    return t ? t === 'dark' : Boolean(window.matchMedia && matchMedia('(prefers-color-scheme: dark)').matches);
  }
  var toastTimer;
  function toast(text) { if (!live) return; live.textContent = text; live.dataset.show = 'true'; clearTimeout(toastTimer); toastTimer = setTimeout(function () { live.dataset.show = 'false'; }, 2600); }
  function counts() {
    cartCount.textContent = String(db.cart.reduce(function (n, l) { return n + l.qty; }, 0));
    wishCount.textContent = String(db.wish.length);
  }

  /* ------------------------------------------------------------------ routing */
  function route() {
    var parts = location.hash.replace(/^#\/?/, '').split('/');
    return {name: parts[0] || 'shop', arg: decodeURIComponent(parts[1] || '')};
  }
  function render() {
    var r = route();
    document.querySelectorAll('[data-nav]').forEach(function (a) { if (a.dataset.nav === r.name) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
    main.textContent = '';
    var page = ({shop: shopPage, product: productPage, wishlist: wishPage, checkout: checkoutPage, order: orderPage, orders: ordersPage, admin: adminPage})[r.name] || shopPage;
    main.append(page(r.arg));
    counts();
  }
  window.addEventListener('hashchange', function () { closeOverlay(); render(); window.scrollTo(0, 0); });

  /* ------------------------------------------------------------------ shop */
  function filtered() {
    var q = ui.q.trim().toLowerCase();
    var list = db.products.filter(function (p) {
      if (ui.category && p.category !== ui.category) return false;
      if (ui.inStock && p.stock <= 0) return false;
      if (ui.min !== '' && p.price < Number(ui.min)) return false;
      if (ui.max !== '' && p.price > Number(ui.max)) return false;
      if (q && (p.name + ' ' + p.category + ' ' + (p.description || '') + ' ' + (p.tags || []).join(' ')).toLowerCase().indexOf(q) === -1) return false;
      return true;
    });
    var sorters = {
      popular: function (a, b) { return (b.badge === 'Bestseller') - (a.badge === 'Bestseller') || b.rating - a.rating; },
      low: function (a, b) { return a.price - b.price; }, high: function (a, b) { return b.price - a.price; },
      rating: function (a, b) { return b.rating - a.rating; }, newest: function (a, b) { return (b.added || 0) - (a.added || 0); }
    };
    return list.sort(sorters[ui.sort] || sorters.popular);
  }
  function card(p) {
    var saved = db.wish.indexOf(p.id) !== -1;
    return el('article', {class: 'st-card'}, [
      el('a', {href: '#/product/' + encodeURIComponent(p.id), class: 'st-card-pic', 'aria-label': p.name}, [picture(p), p.badge ? el('span', {class: 'st-badge', text: p.badge}) : null]),
      el('button', {type: 'button', class: 'st-heart', 'aria-pressed': saved ? 'true' : 'false', 'aria-label': (saved ? 'Remove ' : 'Save ') + p.name, text: saved ? '♥' : '♡', onclick: function () { toggleWish(p.id); }}),
      el('div', {class: 'st-card-body'}, [
        el('span', {class: 'st-cat', text: p.category}),
        el('h3', {}, [el('a', {href: '#/product/' + encodeURIComponent(p.id), text: p.name})]),
        p.unit ? el('span', {class: 'st-unit', text: p.unit}) : null,
        stars(p.rating), priceTag(p), stockNote(p),
        el('button', {type: 'button', class: 'st-primary', disabled: p.stock <= 0, text: p.stock <= 0 ? 'Sold out' : 'Add to cart', onclick: function () { addToCart(p.id, 1); }})
      ])
    ]);
  }
  function shopPage() {
    var list = filtered();
    var chips = el('div', {class: 'st-chips', role: 'group', 'aria-label': 'Categories'}, [''].concat(SPEC.categories || []).map(function (c) {
      return el('button', {type: 'button', class: 'st-chip', 'aria-pressed': ui.category === c ? 'true' : 'false', text: c || 'All', onclick: function () { ui.category = c; render(); }});
    }));
    var sort = el('select', {'aria-label': 'Sort products', onchange: function (e) { ui.sort = e.target.value; render(); }},
      [['popular', 'Most popular'], ['low', 'Price: low to high'], ['high', 'Price: high to low'], ['rating', 'Top rated'], ['newest', 'Newest']].map(function (o) {
        return el('option', {value: o[0], selected: ui.sort === o[0], text: o[1]});
      }));
    var filters = el('div', {class: 'st-filters'}, [
      el('label', {}, ['Min ', el('input', {type: 'number', min: '0', inputmode: 'numeric', value: ui.min, 'aria-label': 'Minimum price', onchange: function (e) { ui.min = e.target.value; render(); }})]),
      el('label', {}, ['Max ', el('input', {type: 'number', min: '0', inputmode: 'numeric', value: ui.max, 'aria-label': 'Maximum price', onchange: function (e) { ui.max = e.target.value; render(); }})]),
      el('label', {class: 'st-check'}, [el('input', {type: 'checkbox', checked: ui.inStock, onchange: function (e) { ui.inStock = e.target.checked; render(); }}), ' In stock only']),
      sort
    ]);
    var ship = SPEC.shipping || {};
    return el('div', {class: 'st-page'}, [
      el('section', {class: 'st-hero'}, [
        el('div', {}, [el('h1', {text: SPEC.title}), el('p', {text: SPEC.tagline || ''}),
          el('p', {class: 'st-hero-note', text: ship.free_above ? 'Free delivery on orders over ' + money(ship.free_above) + ' · ' + (ship.days || '') : 'Delivery in ' + (ship.days || '3-5 business days')})]),
        (SPEC.coupons || [])[0] ? el('div', {class: 'st-offer'}, [el('span', {text: 'Use code'}), el('strong', {text: SPEC.coupons[0].code}), el('span', {text: SPEC.coupons[0].percent + '% off' + (SPEC.coupons[0].min ? ' over ' + money(SPEC.coupons[0].min) : '')})]) : null
      ]),
      chips, filters,
      el('p', {class: 'st-muted', 'aria-live': 'polite', text: list.length + (list.length === 1 ? ' product' : ' products') + (ui.q ? ' for “' + ui.q + '”' : '')}),
      list.length ? el('div', {class: 'st-grid'}, list.map(card)) :
        el('div', {class: 'st-empty'}, [el('h2', {text: 'No products match'}), el('p', {text: 'Try another search or clear the filters.'}),
          el('button', {type: 'button', class: 'st-secondary', text: 'Clear filters', onclick: function () { ui = {q: '', category: '', sort: 'popular', min: '', max: '', inStock: false, coupon: ui.coupon}; shell(); render(); }})])
    ]);
  }

  /* ------------------------------------------------------------------ product */
  function productPage(id) {
    var p = product(id);
    if (!p) return el('div', {class: 'st-empty'}, [el('h1', {text: 'Product not found'}), el('a', {href: '#/shop', text: 'Back to the shop'})]);
    var qty = el('input', {type: 'number', min: '1', max: String(Math.max(1, p.stock)), value: '1', 'aria-label': 'Quantity', class: 'st-qty-input'});
    var variant = (p.variants || []).length ? el('select', {'aria-label': 'Option'}, p.variants.map(function (v) { return el('option', {value: v, text: v}); })) : null;
    var related = db.products.filter(function (x) { return x.category === p.category && x.id !== p.id; }).slice(0, 4);
    return el('div', {class: 'st-page'}, [
      el('nav', {class: 'st-crumbs', 'aria-label': 'Breadcrumb'}, [el('a', {href: '#/shop', text: 'Shop'}), ' / ', el('a', {href: '#/shop', onclick: function () { ui.category = p.category; }, text: p.category}), ' / ', el('span', {text: p.name})]),
      el('section', {class: 'st-detail'}, [
        el('div', {class: 'st-detail-pic'}, [picture(p, 'large'), p.badge ? el('span', {class: 'st-badge', text: p.badge}) : null]),
        el('div', {class: 'st-detail-body'}, [
          el('span', {class: 'st-cat', text: p.category}), el('h1', {text: p.name}), p.unit ? el('span', {class: 'st-unit', text: p.unit}) : null,
          stars(p.rating), priceTag(p),
          el('p', {class: 'st-muted', text: 'Inclusive of ' + (p.gst || 0) + '% GST (' + money(p.price * (p.gst || 0) / (100 + (p.gst || 0))) + ')'}),
          stockNote(p), el('p', {text: p.description || ''}),
          (p.tags || []).length ? el('div', {class: 'st-tags'}, p.tags.map(function (t) { return el('span', {text: t}); })) : null,
          el('div', {class: 'st-buy'}, [variant, el('label', {class: 'st-qty'}, ['Qty ', qty]),
            el('button', {type: 'button', class: 'st-primary', disabled: p.stock <= 0, text: p.stock <= 0 ? 'Sold out' : 'Add to cart', onclick: function () { addToCart(p.id, Number(qty.value) || 1, variant && variant.value); }}),
            el('button', {type: 'button', class: 'st-secondary', text: db.wish.indexOf(p.id) !== -1 ? '♥ Saved' : '♡ Save', onclick: function () { toggleWish(p.id); render(); }})]),
          el('ul', {class: 'st-points'}, [el('li', {text: 'Delivery in ' + ((SPEC.shipping || {}).days || '3-5 business days')}),
            (SPEC.policies || {}).returns ? el('li', {text: SPEC.policies.returns}) : null, el('li', {text: 'Secure checkout (demo payments)'})])
        ])
      ]),
      related.length ? el('section', {}, [el('h2', {text: 'More in ' + p.category}), el('div', {class: 'st-grid'}, related.map(card))]) : null
    ]);
  }

  /* ------------------------------------------------------------------ wishlist */
  function toggleWish(id) {
    var i = db.wish.indexOf(id);
    if (i === -1) { db.wish.push(id); toast('Saved to your wishlist'); } else { db.wish.splice(i, 1); toast('Removed from your wishlist'); }
    persist(); render();
  }
  function wishPage() {
    var list = db.wish.map(product).filter(Boolean);
    return el('div', {class: 'st-page'}, [el('h1', {text: 'Wishlist'}),
      list.length ? el('div', {class: 'st-grid'}, list.map(card)) : el('div', {class: 'st-empty'}, [el('p', {text: 'Tap ♡ on a product to save it here.'}), el('a', {href: '#/shop', class: 'st-primary', text: 'Browse products'})])]);
  }

  /* ------------------------------------------------------------------ cart */
  function addToCart(id, qty, variant) {
    var p = product(id);
    if (!p || p.stock <= 0) return;
    var line = db.cart.filter(function (l) { return l.id === id && (l.variant || '') === (variant || ''); })[0];
    var have = db.cart.filter(function (l) { return l.id === id; }).reduce(function (n, l) { return n + l.qty; }, 0);
    var add = Math.max(0, Math.min(qty, p.stock - have));
    if (!add) { toast('No more stock of ' + p.name); return; }
    if (line) line.qty += add; else db.cart.push({id: id, qty: add, variant: variant || ''});
    persist(); counts(); toast(p.name + ' added to cart');
    if (document.querySelector('.st-drawer')) openCart();
  }
  var overlay = null, opener = null;
  function closeOverlay() { if (overlay) { overlay.remove(); overlay = null; if (opener && opener.focus) opener.focus(); } }
  function openCart() {
    var focusBack = overlay ? opener : document.activeElement;
    closeOverlay(); opener = focusBack;
    var lines = cartLines();
    var t = totals(lines, ui.coupon);
    var code = el('input', {type: 'text', placeholder: 'Coupon code', 'aria-label': 'Coupon code', value: ui.coupon});
    var panel = el('aside', {class: 'st-drawer', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Your cart'}, [
      el('div', {class: 'st-drawer-head'}, [el('h2', {text: 'Your cart (' + t.items + ')'}), el('button', {type: 'button', class: 'st-ghost', 'aria-label': 'Close cart', text: '✕', onclick: closeOverlay})]),
      lines.length ? el('ul', {class: 'st-lines'}, lines.map(function (l) {
        var p = product(l.id);
        return el('li', {}, [picture(p, 'thumb'), el('div', {}, [el('strong', {text: l.name}), l.variant ? el('small', {text: l.variant}) : null, el('span', {text: money(l.price)})]),
          el('div', {class: 'st-stepper'}, [
            el('button', {type: 'button', 'aria-label': 'One less ' + l.name, text: '−', onclick: function () { changeQty(l.id, l.variant, -1); }}),
            el('span', {'aria-live': 'polite', text: String(l.qty)}),
            el('button', {type: 'button', 'aria-label': 'One more ' + l.name, text: '+', disabled: cartQty(l.id) >= l.stock, onclick: function () { changeQty(l.id, l.variant, 1); }})]),
          el('button', {type: 'button', class: 'st-link', text: 'Remove', onclick: function () { changeQty(l.id, l.variant, -l.qty); }})]);
      })) : el('div', {class: 'st-empty'}, [el('p', {text: 'Your cart is empty.'})]),
      lines.length ? el('form', {class: 'st-coupon', onsubmit: function (e) { e.preventDefault(); ui.coupon = code.value.trim().toUpperCase(); openCart(); var r = totals(cartLines(), ui.coupon); toast(r.couponError || (r.coupon ? r.coupon + ' applied' : 'Coupon removed')); }},
        [code, el('button', {type: 'submit', class: 'st-secondary', text: 'Apply'})]) : null,
      t.couponError ? el('p', {class: 'st-error', role: 'alert', text: t.couponError}) : null,
      lines.length ? summary(t) : null,
      lines.length ? el('a', {href: '#/checkout', class: 'st-primary st-block', text: 'Checkout · ' + money(t.total)}) : el('a', {href: '#/shop', class: 'st-primary st-block', onclick: closeOverlay, text: 'Start shopping'})
    ]);
    overlay = el('div', {class: 'st-overlay', onclick: function (e) { if (e.target === overlay) closeOverlay(); }}, [panel]);
    document.body.append(overlay);
    var first = panel.querySelector('button'); if (first) first.focus();
  }
  function cartQty(id) { return db.cart.filter(function (l) { return l.id === id; }).reduce(function (n, l) { return n + l.qty; }, 0); }
  function changeQty(id, variant, delta) {
    db.cart = db.cart.map(function (l) { return l.id === id && (l.variant || '') === (variant || '') ? Object.assign({}, l, {qty: l.qty + delta}) : l; }).filter(function (l) { return l.qty > 0; });
    persist(); counts(); openCart();
    if (route().name === 'checkout') render();
  }
  function summary(t) {
    return el('dl', {class: 'st-summary'}, [
      el('dt', {text: 'Subtotal (' + t.items + ' items)'}), el('dd', {text: money(t.subtotal)}),
      t.discount ? el('dt', {text: 'Coupon ' + t.coupon}) : null, t.discount ? el('dd', {class: 'st-save', text: '− ' + money(t.discount)}) : null,
      el('dt', {text: 'Delivery'}), el('dd', {text: t.shipping ? money(t.shipping) : 'Free'}),
      el('dt', {class: 'st-total', text: 'Total'}), el('dd', {class: 'st-total', text: money(t.total)}),
      el('dt', {class: 'st-muted', text: 'Includes GST'}), el('dd', {class: 'st-muted', text: money(t.gst)})
    ]);
  }

  /* ------------------------------------------------------------------ checkout */
  function field(label, name, attrs, value) {
    var input = attrs.tag === 'select' ? el('select', {name: name, id: 'f-' + name, required: true}, [el('option', {value: '', text: 'Choose…'})].concat(attrs.options.map(function (o) { return el('option', {value: o, selected: o === value, text: o}); })))
      : el(attrs.tag || 'input', Object.assign({name: name, id: 'f-' + name, value: value || ''}, attrs, {tag: null, options: null}));
    if (attrs.tag === 'textarea') input.textContent = value || '';
    return el('div', {class: 'st-field'}, [el('label', {for: 'f-' + name, text: label}), input, el('small', {class: 'st-error', id: 'e-' + name, 'aria-live': 'polite'})]);
  }
  function checkoutPage() {
    var lines = cartLines();
    if (!lines.length) return el('div', {class: 'st-empty'}, [el('h1', {text: 'Your cart is empty'}), el('a', {href: '#/shop', class: 'st-primary', text: 'Browse products'})]);
    var t = totals(lines, ui.coupon);
    var c = db.customer || {};
    var form = el('form', {class: 'st-checkout', novalidate: true, onsubmit: placeOrder}, [
      el('fieldset', {}, [el('legend', {text: 'Contact'}),
        field('Full name', 'name', {autocomplete: 'name', required: true}, c.name),
        field('Mobile number', 'phone', {type: 'tel', autocomplete: 'tel', inputmode: 'numeric', required: true, placeholder: '10-digit mobile'}, c.phone),
        field('Email', 'email', {type: 'email', autocomplete: 'email', required: true}, c.email)]),
      el('fieldset', {}, [el('legend', {text: 'Delivery address'}),
        field('Address', 'address', {tag: 'textarea', rows: '2', autocomplete: 'street-address', required: true}, c.address),
        field('City', 'city', {autocomplete: 'address-level2', required: true}, c.city),
        field('State', 'state', {tag: 'select', options: STATES}, c.state),
        field('PIN code', 'pin', {inputmode: 'numeric', autocomplete: 'postal-code', required: true, placeholder: '6 digits'}, c.pin)]),
      el('fieldset', {class: 'st-pay'}, [el('legend', {text: 'Payment'}),
        el('p', {class: 'st-demo-note', text: 'Demo payment: no money is charged and no card details are stored.'})].concat(['UPI', 'Card', 'Cash on delivery'].map(function (m, i) {
          return el('label', {class: 'st-radio'}, [el('input', {type: 'radio', name: 'payment', value: m, checked: i === 0}), ' ' + m]);
        }))),
      el('button', {type: 'submit', class: 'st-primary st-block', text: 'Place order · ' + money(t.total)})
    ]);
    return el('div', {class: 'st-page'}, [el('h1', {text: 'Checkout'}), el('div', {class: 'st-checkout-grid'}, [form,
      el('aside', {class: 'st-panel'}, [el('h2', {text: 'Order summary'}), el('ul', {class: 'st-mini'}, lines.map(function (l) {
        return el('li', {}, [el('span', {text: l.qty + ' × ' + l.name + (l.variant ? ' (' + l.variant + ')' : '')}), el('span', {text: money(l.qty * l.price)})]);
      })), summary(t), el('button', {type: 'button', class: 'st-link', text: 'Edit cart', onclick: openCart})])])]);
  }
  function placeOrder(e) {
    e.preventDefault();
    var form = e.target, data = {};
    new FormData(form).forEach(function (v, k) { data[k] = String(v).trim(); });
    var checks = {
      name: data.name.length >= 2 || 'Enter your name.',
      phone: /^[6-9]\d{9}$/.test(data.phone.replace(/[\s-]/g, '').replace(/^(\+?91)/, '')) || 'Enter a valid 10-digit mobile number.',
      email: /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(data.email) || 'Enter a valid email address.',
      address: data.address.length >= 5 || 'Enter your full address.',
      city: data.city.length >= 2 || 'Enter your city.',
      state: Boolean(data.state) || 'Choose your state.',
      pin: /^[1-9]\d{5}$/.test(data.pin) || 'Enter a valid 6-digit PIN code.'
    };
    var firstBad = null;
    Object.keys(checks).forEach(function (k) {
      var bad = checks[k] !== true, input = form.querySelector('[name="' + k + '"]');
      $('#e-' + k).textContent = bad ? checks[k] : '';
      input.setAttribute('aria-invalid', bad ? 'true' : 'false');
      if (bad && !firstBad) firstBad = input;
    });
    if (firstBad) { firstBad.focus(); return; }
    var lines = cartLines();
    var short = lines.filter(function (l) { return l.qty > product(l.id).stock; })[0];
    if (short) { toast('Only ' + product(short.id).stock + ' of ' + short.name + ' left. Update your cart.'); openCart(); return; }
    var t = totals(lines, ui.coupon);
    var order = {id: 'ORD' + uid(), at: Date.now(), status: 'Placed', lines: lines.map(function (l) { return {id: l.id, name: l.name, price: l.price, gst: l.gst, qty: l.qty, variant: l.variant}; }),
      totals: t, payment: data.payment, customer: {name: data.name, phone: data.phone, email: data.email, address: data.address, city: data.city, state: data.state, pin: data.pin}};
    lines.forEach(function (l) { var p = product(l.id); p.stock = Math.max(0, p.stock - l.qty); });
    db.orders.unshift(order); db.cart = []; db.customer = order.customer; ui.coupon = '';
    persist();
    location.hash = '#/order/' + order.id;
  }

  /* ------------------------------------------------------------------ orders */
  function orderById(id) { return db.orders.filter(function (o) { return o.id === id; })[0]; }
  function invoice(o) {
    return el('section', {class: 'st-panel st-invoice'}, [
      el('div', {class: 'st-invoice-head'}, [el('div', {}, [el('strong', {text: SPEC.title}), el('p', {class: 'st-muted', text: (SPEC.contact || {}).address || ''})]),
        el('div', {}, [el('strong', {text: 'Order ' + o.id}), el('p', {class: 'st-muted', text: when(o.at)}), el('span', {class: 'st-status', 'data-status': o.status, text: o.status})])]),
      el('p', {}, [el('strong', {text: o.customer.name}), el('br'), o.customer.address + ', ' + o.customer.city + ', ' + o.customer.state + ' ' + o.customer.pin, el('br'), o.customer.phone + ' · ' + o.customer.email]),
      el('table', {class: 'st-table'}, [el('thead', {}, [el('tr', {}, ['Item', 'Qty', 'Price', 'GST', 'Amount'].map(function (h) { return el('th', {scope: 'col', text: h}); }))]),
        el('tbody', {}, o.lines.map(function (l) { return el('tr', {}, [el('td', {text: l.name + (l.variant ? ' (' + l.variant + ')' : '')}), el('td', {text: String(l.qty)}), el('td', {text: money(l.price)}), el('td', {text: (l.gst || 0) + '%'}), el('td', {text: money(l.price * l.qty)})]); }))]),
      summary(o.totals), el('p', {class: 'st-muted', text: 'Paid with ' + o.payment + ' (demo payment).'})
    ]);
  }
  function orderPage(id) {
    var o = orderById(id);
    if (!o) return el('div', {class: 'st-empty'}, [el('h1', {text: 'Order not found'}), el('a', {href: '#/orders', text: 'See your orders'})]);
    return el('div', {class: 'st-page'}, [
      el('div', {class: 'st-confirm'}, [el('span', {class: 'st-tick', 'aria-hidden': 'true', text: '✓'}), el('div', {}, [el('h1', {text: 'Thank you, ' + o.customer.name.split(' ')[0] + '!'}),
        el('p', {text: 'Order ' + o.id + ' is placed. It will reach you in ' + ((SPEC.shipping || {}).days || '3-5 business days') + '.'})])]),
      invoice(o),
      el('div', {class: 'st-actions'}, [el('button', {type: 'button', class: 'st-secondary', text: 'Print invoice', onclick: function () { window.print(); }}), el('a', {href: '#/shop', class: 'st-primary', text: 'Continue shopping'})])
    ]);
  }
  function ordersPage() {
    return el('div', {class: 'st-page'}, [el('h1', {text: 'Orders'}),
      db.orders.length ? el('div', {class: 'st-orders'}, db.orders.map(function (o) {
        return el('a', {class: 'st-order', href: '#/order/' + o.id}, [el('div', {}, [el('strong', {text: o.id}), el('span', {class: 'st-muted', text: when(o.at) + ' · ' + o.lines.length + ' item(s)'})]),
          el('span', {class: 'st-status', 'data-status': o.status, text: o.status}), el('strong', {text: money(o.totals.total)})]);
      })) : el('div', {class: 'st-empty'}, [el('p', {text: 'No orders yet.'})])]);
  }

  /* ------------------------------------------------------------------ admin */
  function csv(rows) { return rows.map(function (r) { return r.map(function (v) { v = String(v === undefined || v === null ? '' : v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }).join(','); }).join('\n'); }
  function download(name, text) {
    var a = el('a', {href: URL.createObjectURL(new Blob([text], {type: 'text/csv'})), download: name});
    document.body.append(a); a.click(); a.remove();
  }
  function adminPage(tab) {
    tab = tab || 'overview';
    var live = db.orders.filter(function (o) { return o.status !== 'Cancelled'; });
    var revenue = live.reduce(function (n, o) { return n + o.totals.total; }, 0);
    var low = db.products.filter(function (p) { return p.stock <= 5; });
    var byCat = {};
    live.forEach(function (o) { o.lines.forEach(function (l) { var p = product(l.id); var c = p ? p.category : 'Other'; byCat[c] = (byCat[c] || 0) + l.price * l.qty; }); });
    var top = Math.max.apply(null, Object.keys(byCat).map(function (k) { return byCat[k]; }).concat([1]));
    var tabs = el('div', {class: 'st-tabs', role: 'tablist'}, [['overview', 'Overview'], ['products', 'Products'], ['orders', 'Orders']].map(function (x) {
      return el('a', {role: 'tab', href: '#/admin/' + x[0], 'aria-selected': tab === x[0] ? 'true' : 'false', text: x[1]});
    }));
    var body;
    if (tab === 'products') body = productAdmin();
    else if (tab === 'orders') body = orderAdmin();
    else body = el('div', {class: 'st-page'}, [
      el('div', {class: 'st-metrics'}, [metric('Revenue', money(revenue)), metric('Orders', String(live.length)), metric('Average order', money(live.length ? revenue / live.length : 0)), metric('Low or out of stock', String(low.length))]),
      el('section', {class: 'st-panel'}, [el('h2', {text: 'Sales by category'}), Object.keys(byCat).length ? el('ul', {class: 'st-bars'}, Object.keys(byCat).sort(function (a, b) { return byCat[b] - byCat[a]; }).map(function (k) {
        return el('li', {}, [el('span', {text: k}), el('span', {class: 'st-bar'}, [el('span', {style: 'width:' + Math.max(3, byCat[k] / top * 100) + '%'})]), el('strong', {text: money(byCat[k])})]);
      })) : el('p', {class: 'st-muted', text: 'No sales yet.'})]),
      el('section', {class: 'st-panel'}, [el('h2', {text: 'Restock soon'}), low.length ? el('ul', {class: 'st-mini'}, low.map(function (p) { return el('li', {}, [el('span', {text: p.name}), stockNote(p)]); })) : el('p', {class: 'st-muted', text: 'Every product is well stocked.'})])
    ]);
    return el('div', {class: 'st-page'}, [el('div', {class: 'st-admin-head'}, [el('h1', {text: 'Store admin'}),
      el('button', {type: 'button', class: 'st-link', text: 'Reset demo data', onclick: function () { if (confirm('Reset products, orders and cart to the original demo data?')) { ['products', 'orders', 'cart', 'wish'].forEach(function (k) { localStorage.removeItem(KEY + k); }); location.reload(); } }})]), tabs, body]);
  }
  function metric(label, value) { return el('div', {class: 'st-metric'}, [el('span', {text: label}), el('strong', {text: value})]); }
  function productAdmin() {
    return el('div', {class: 'st-page'}, [
      el('div', {class: 'st-actions'}, [el('button', {type: 'button', class: 'st-primary', text: '+ Add product', onclick: function () { editProduct(null); }}),
        el('button', {type: 'button', class: 'st-secondary', text: 'Export CSV', onclick: function () {
          download('products.csv', csv([['id', 'name', 'category', 'price', 'mrp', 'gst', 'stock', 'unit']].concat(db.products.map(function (p) { return [p.id, p.name, p.category, p.price, p.mrp || '', p.gst, p.stock, p.unit || '']; }))));
        }})]),
      el('div', {class: 'st-table-wrap'}, [el('table', {class: 'st-table'}, [el('thead', {}, [el('tr', {}, ['Product', 'Category', 'Price', 'Stock', ''].map(function (h) { return el('th', {scope: 'col', text: h}); }))]),
        el('tbody', {}, db.products.map(function (p) {
          var stock = el('input', {type: 'number', min: '0', value: String(p.stock), 'aria-label': 'Stock of ' + p.name, class: 'st-qty-input', onchange: function (e) { p.stock = Math.max(0, parseInt(e.target.value, 10) || 0); persist(); toast('Stock updated'); }});
          return el('tr', {}, [el('td', {text: p.name}), el('td', {text: p.category}), el('td', {text: money(p.price)}), el('td', {}, [stock]),
            el('td', {class: 'st-row-actions'}, [el('button', {type: 'button', class: 'st-link', text: 'Edit', onclick: function () { editProduct(p); }}),
              el('button', {type: 'button', class: 'st-link st-danger', text: 'Delete', onclick: function () { if (confirm('Delete ' + p.name + '?')) { db.products = db.products.filter(function (x) { return x !== p; }); db.cart = db.cart.filter(function (l) { return l.id !== p.id; }); persist(); render(); } }})])]);
        }))])])
    ]);
  }
  function editProduct(p) {
    var opener0 = document.activeElement;
    closeOverlay(); opener = opener0;
    var isNew = !p;
    p = p || {id: '', name: '', category: (SPEC.categories || [])[0] || 'Shop', price: '', mrp: '', gst: 18, stock: 10, unit: '', description: ''};
    var form = el('form', {class: 'st-form', novalidate: true, onsubmit: function (e) {
      e.preventDefault();
      var d = {};
      new FormData(form).forEach(function (v, k) { d[k] = String(v).trim(); });
      var price = Number(d.price);
      if (!d.name || !(price > 0)) { $('#e-admin', form).textContent = 'Enter a name and a price above zero.'; return; }
      var data = {name: d.name, category: d.category || 'Shop', price: price, mrp: Number(d.mrp) > price ? Number(d.mrp) : undefined,
        gst: Number(d.gst) || 0, stock: Math.max(0, parseInt(d.stock, 10) || 0), unit: d.unit, description: d.description};
      if (isNew) {
        data.id = d.name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') + '-' + uid().slice(-4).toLowerCase();
        data.rating = 4.5; data.added = Date.now();
        db.products.unshift(data);
        if ((SPEC.categories || []).indexOf(data.category) === -1) SPEC.categories.push(data.category);
      } else Object.assign(p, data);
      persist(); closeOverlay(); render(); toast(isNew ? 'Product added' : 'Product updated');
    }}, [
      el('h2', {text: isNew ? 'Add product' : 'Edit product'}),
      field('Name', 'name', {required: true}, p.name),
      el('div', {class: 'st-field'}, [el('label', {for: 'f-category', text: 'Category'}), el('input', {id: 'f-category', name: 'category', list: 'st-cats', value: p.category}),
        el('datalist', {id: 'st-cats'}, (SPEC.categories || []).map(function (c) { return el('option', {value: c}); }))]),
      el('div', {class: 'st-row'}, [field('Price (incl. GST)', 'price', {type: 'number', min: '0', step: '0.01', required: true}, String(p.price)), field('MRP', 'mrp', {type: 'number', min: '0', step: '0.01'}, p.mrp ? String(p.mrp) : '')]),
      el('div', {class: 'st-row'}, [field('GST %', 'gst', {tag: 'select', options: ['0', '5', '12', '18', '28']}, String(p.gst)), field('Stock', 'stock', {type: 'number', min: '0'}, String(p.stock))]),
      field('Unit or size', 'unit', {}, p.unit), field('Description', 'description', {tag: 'textarea', rows: '3'}, p.description),
      el('p', {class: 'st-error', id: 'e-admin', role: 'alert'}),
      el('div', {class: 'st-actions'}, [el('button', {type: 'button', class: 'st-secondary', text: 'Cancel', onclick: closeOverlay}), el('button', {type: 'submit', class: 'st-primary', text: 'Save'})])
    ]);
    var panel = el('div', {class: 'st-dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': isNew ? 'Add product' : 'Edit product'}, [form]);
    overlay = el('div', {class: 'st-overlay st-center', onclick: function (e) { if (e.target === overlay) closeOverlay(); }}, [panel]);
    document.body.append(overlay);
    form.querySelector('input').focus();
  }
  function orderAdmin() {
    return el('div', {class: 'st-page'}, [
      el('div', {class: 'st-actions'}, [el('button', {type: 'button', class: 'st-secondary', text: 'Export orders CSV', onclick: function () {
        download('orders.csv', csv([['order', 'date', 'customer', 'phone', 'city', 'items', 'total', 'payment', 'status']].concat(db.orders.map(function (o) {
          return [o.id, new Date(o.at).toISOString(), o.customer.name, o.customer.phone, o.customer.city, o.lines.reduce(function (n, l) { return n + l.qty; }, 0), o.totals.total, o.payment, o.status];
        }))));
      }})]),
      el('div', {class: 'st-table-wrap'}, [el('table', {class: 'st-table'}, [el('thead', {}, [el('tr', {}, ['Order', 'Customer', 'Total', 'Status'].map(function (h) { return el('th', {scope: 'col', text: h}); }))]),
        el('tbody', {}, db.orders.map(function (o) {
          var status = el('select', {'aria-label': 'Status of ' + o.id, onchange: function (e) {
            var before = o.status; o.status = e.target.value;
            if (o.status === 'Cancelled' && before !== 'Cancelled') o.lines.forEach(function (l) { var p = product(l.id); if (p) p.stock += l.qty; });
            if (before === 'Cancelled' && o.status !== 'Cancelled') o.lines.forEach(function (l) { var p = product(l.id); if (p) p.stock = Math.max(0, p.stock - l.qty); });
            persist(); toast(o.id + ' is now ' + o.status);
          }}, STATUSES.map(function (s) { return el('option', {value: s, selected: s === o.status, text: s}); }));
          return el('tr', {}, [el('td', {}, [el('a', {href: '#/order/' + o.id, text: o.id}), el('br'), el('small', {class: 'st-muted', text: when(o.at)})]),
            el('td', {text: o.customer.name + ', ' + o.customer.city}), el('td', {text: money(o.totals.total)}), el('td', {}, [status])]);
        }))])])
    ]);
  }

  /* ------------------------------------------------------------------ start */
  function start() {
    shell(); render();
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeOverlay(); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
