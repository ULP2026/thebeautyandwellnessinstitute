// TBWI Shop: catalog, pricing and Stripe helpers shared by the /api/checkout functions.
// Prices are always taken from this file on the server, never from the browser.
'use strict';

const crypto = require('crypto');

const PRODUCTS = {
  d3: { name: 'Vitamin D3 5000 + K', brand: 'Metagenics', unit: '60 Softgels', price: 2999, img: '/assets/site/a431485251b35956.jpg' },
  optimag: { name: 'OptiMag Neuro (Magnesium)', brand: 'XYMOGEN', unit: '90 capsules', price: 5999, img: '/assets/site/4fc39552c03f23c9.jpg' },
  mitopure: { name: 'Cellular Longevity PRO, Mitopure (Urolithin A) 1000mg', brand: 'Timeline', unit: '60 capsules', price: 12599, img: '/assets/site/61bd9ff0f291f43b.jpg' },
  omega: { name: 'Ultimate Omega Mini', brand: 'Nordic Naturals', unit: '60 Softgels', price: 3699, img: '/assets/site/14af726c4f8a1746.jpg' },
  creatine: { name: 'Creatine + Collagen, Unflavored', brand: 'Ancient Nutrition', unit: '5.8 Ounces', price: 3299, img: '/assets/site/19b69fb459a3ccfe.jpg' }
};

const CLINIC = {
  name: 'The Beauty and Wellness Institute',
  phone: '941-554-7546',
  address: { line1: '6114 Manatee Ave W', city: 'Bradenton', state: 'FL', postal_code: '34209', country: 'US' }
};

const MAX_QTY = 20;
const env = (k, d) => (process.env[k] === undefined || process.env[k] === '' ? d : process.env[k]);
const intEnv = (k, d) => { const n = parseInt(env(k, ''), 10); return Number.isFinite(n) && n >= 0 ? n : d; };

function shippingConfig() {
  return {
    flat: intEnv('SHOP_SHIPPING_FLAT_CENTS', 695),
    freeOver: intEnv('SHOP_FREE_SHIPPING_MIN_CENTS', 7500),
    pickup: env('SHOP_LOCAL_PICKUP', 'true') !== 'false'
  };
}

function taxEnabled() { return env('STRIPE_TAX_ENABLED', 'false') === 'true'; }
function isConfigured() { return !!(process.env.STRIPE_SECRET_KEY && process.env.STRIPE_PUBLISHABLE_KEY); }

class ShopError extends Error {
  constructor(message, status) { super(message); this.status = status || 400; }
}

// Validates [{id, qty}] from the browser against the catalog.
function normalizeItems(raw) {
  if (!Array.isArray(raw) || !raw.length) throw new ShopError('Your bag is empty.');
  const merged = {};
  for (const it of raw) {
    const id = it && String(it.id);
    const qty = it && Number(it.qty);
    if (!PRODUCTS[id]) throw new ShopError('An item in your bag is no longer available. Please remove it and try again.');
    if (!Number.isInteger(qty) || qty < 1) throw new ShopError('Please check the quantities in your bag.');
    merged[id] = (merged[id] || 0) + qty;
  }
  return Object.keys(merged).map(id => {
    if (merged[id] > MAX_QTY) throw new ShopError('You can order up to ' + MAX_QTY + ' of each item online. Call us for larger orders.');
    const p = PRODUCTS[id];
    return { id, name: p.name, brand: p.brand, unit: p.unit, img: p.img, qty: merged[id], price: p.price, amount: p.price * merged[id] };
  });
}

function shippingFor(method, subtotal) {
  const cfg = shippingConfig();
  if (method === 'pickup') {
    if (!cfg.pickup) throw new ShopError('Local pickup is not available right now.');
    return 0;
  }
  if (method !== 'ship') throw new ShopError('Please choose a delivery method.');
  return subtotal >= cfg.freeOver ? 0 : cfg.flat;
}

const clean = (v, max) => String(v == null ? '' : v).trim().slice(0, max || 200);

function normalizeAddress(a, label) {
  a = a || {};
  const out = {
    line1: clean(a.line1), line2: clean(a.line2), city: clean(a.city, 100),
    state: clean(a.state, 50).toUpperCase(), postal_code: clean(a.postal_code, 20), country: clean(a.country || 'US', 2).toUpperCase()
  };
  if (!out.line1 || !out.city || !out.state || !out.postal_code) throw new ShopError('Please complete the ' + label + ' address.');
  if (out.country !== 'US') throw new ShopError('We currently ship within the United States only.');
  if (!/^\d{5}(-\d{4})?$/.test(out.postal_code)) throw new ShopError('Please enter a valid ZIP code for the ' + label + ' address.');
  return out;
}

// ---------- Stripe REST (no SDK, so the site needs no build step) ----------
function encodeForm(obj, prefix, out) {
  out = out || [];
  for (const k of Object.keys(obj)) {
    const v = obj[k];
    if (v === undefined || v === null) continue;
    const key = prefix ? prefix + '[' + k + ']' : k;
    if (typeof v === 'object') encodeForm(v, key, out);
    else out.push(encodeURIComponent(key) + '=' + encodeURIComponent(String(v)));
  }
  return out.join('&');
}

async function stripe(method, path, params, idempotencyKey) {
  const key = process.env.STRIPE_SECRET_KEY;
  if (!key) throw new ShopError('Online checkout is not configured.', 503);
  const headers = { Authorization: 'Bearer ' + key, 'Stripe-Version': '2024-06-20' };
  let url = 'https://api.stripe.com/v1/' + path;
  let body;
  if (params && method === 'GET') url += '?' + encodeForm(params);
  else if (params) { body = encodeForm(params); headers['Content-Type'] = 'application/x-www-form-urlencoded'; }
  if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey;
  const r = await fetch(url, { method, headers, body });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const e = data.error || {};
    console.error('Stripe error', r.status, e.type, e.code, e.message);
    const userFacing = e.type === 'card_error' || (e.code && /address|postal|zip|tax_location/.test(e.code));
    throw new ShopError(userFacing && e.message ? e.message : 'We could not reach our payment processor. Please try again.', userFacing ? 400 : 502);
  }
  return data;
}

// Sales tax through Stripe Tax, only when STRIPE_TAX_ENABLED=true.
async function calculateTax(items, shipping, address) {
  if (!taxEnabled()) return { tax: 0, calculation: null };
  const params = {
    currency: 'usd',
    customer_details: { address: { line1: address.line1, line2: address.line2 || undefined, city: address.city, state: address.state, postal_code: address.postal_code, country: address.country }, address_source: 'shipping' },
    line_items: {},
    shipping_cost: { amount: shipping }
  };
  items.forEach((it, i) => { params.line_items[i] = { amount: it.amount, quantity: it.qty, reference: it.id, tax_code: env('STRIPE_TAX_CODE', 'txcd_99999999') }; });
  const calc = await stripe('POST', 'tax/calculations', params);
  return { tax: calc.tax_amount_exclusive || 0, calculation: calc.id };
}

async function priceOrder(body, opts) {
  const items = normalizeItems(body.items);
  const method = body.shippingMethod === 'pickup' ? 'pickup' : 'ship';
  const subtotal = items.reduce((a, it) => a + it.amount, 0);
  const shipping = shippingFor(method, subtotal);
  let tax = 0, calculation = null, taxPending = false;
  if (taxEnabled()) {
    let addr = null;
    if (method === 'pickup') addr = CLINIC.address;
    else if (body.shippingAddress) {
      try { addr = normalizeAddress(body.shippingAddress, 'shipping'); } catch (e) { if (opts && opts.strict) throw e; }
    }
    if (addr) ({ tax, calculation } = await calculateTax(items, shipping, addr));
    else taxPending = true;
  }
  return { items, method, subtotal, shipping, tax, taxPending, calculation, total: subtotal + shipping + tax };
}

function publicTotals(o) {
  return {
    items: o.items.map(it => ({ id: it.id, name: it.name, brand: it.brand, unit: it.unit, img: it.img, qty: it.qty, price: it.price, amount: it.amount })),
    shippingMethod: o.method, subtotal: o.subtotal, shipping: o.shipping, tax: o.tax, taxPending: o.taxPending, total: o.total,
    taxEnabled: taxEnabled()
  };
}

function orderNumber() {
  const d = new Date();
  const ymd = String(d.getUTCFullYear()).slice(2) + String(d.getUTCMonth() + 1).padStart(2, '0') + String(d.getUTCDate()).padStart(2, '0');
  return 'TBWI-' + ymd + '-' + crypto.randomBytes(3).toString('hex').toUpperCase();
}

// ---------- HTTP helpers ----------
async function readBody(req) {
  if (req.body && typeof req.body === 'object' && !Buffer.isBuffer(req.body)) return req.body;
  if (typeof req.body === 'string') return JSON.parse(req.body || '{}');
  const chunks = [];
  for await (const c of req) chunks.push(c);
  const raw = Buffer.concat(chunks).toString('utf8');
  return raw ? JSON.parse(raw) : {};
}

function send(res, status, data) {
  res.statusCode = status;
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  res.setHeader('Cache-Control', 'no-store');
  res.end(JSON.stringify(data));
}

function handler(methods, fn) {
  return async (req, res) => {
    if (!methods.includes(req.method)) { res.setHeader('Allow', methods.join(', ')); return send(res, 405, { error: 'Method not allowed.' }); }
    try {
      if (req.method === 'POST') {
        const origin = req.headers.origin;
        const host = req.headers['x-forwarded-host'] || req.headers.host;
        if (origin && host && new URL(origin).host !== host) return send(res, 403, { error: 'Forbidden.' });
      }
      const body = req.method === 'POST' ? await readBody(req) : {};
      const out = await fn(req, body);
      send(res, 200, out);
    } catch (e) {
      if (!(e instanceof ShopError)) console.error(e);
      send(res, e instanceof ShopError ? e.status : 500, { error: e instanceof ShopError ? e.message : 'Something went wrong. Please try again.' });
    }
  };
}

module.exports = {
  PRODUCTS, CLINIC, ShopError, shippingConfig, taxEnabled, isConfigured, normalizeItems, normalizeAddress, shippingFor,
  priceOrder, publicTotals, orderNumber, stripe, encodeForm, clean, handler, send
};
