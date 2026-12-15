// POST /api/stripe-webhook: Stripe events for completed orders.
// Records the sales tax transaction (when Stripe Tax is on) and, if ORDER_NOTIFY_WEBHOOK_URL is set,
// forwards the order (for example to a GoHighLevel inbound webhook) so the clinic is notified.
'use strict';
const crypto = require('crypto');
const shop = require('./_lib/shop');

async function rawBody(req) {
  const chunks = [];
  for await (const c of req) chunks.push(typeof c === 'string' ? Buffer.from(c) : c);
  return Buffer.concat(chunks);
}

function verify(payload, header, secret) {
  const parts = {};
  String(header || '').split(',').forEach(kv => { const [k, v] = kv.split('='); (parts[k] = parts[k] || []).push(v); });
  const t = parts.t && parts.t[0];
  if (!t || !parts.v1) return false;
  if (Math.abs(Date.now() / 1000 - Number(t)) > 300) return false;
  const expected = crypto.createHmac('sha256', secret).update(t + '.' + payload.toString('utf8')).digest('hex');
  return parts.v1.some(sig => sig && sig.length === expected.length && crypto.timingSafeEqual(Buffer.from(sig), Buffer.from(expected)));
}

module.exports = async (req, res) => {
  if (req.method !== 'POST') return shop.send(res, 405, { error: 'Method not allowed.' });
  const secret = process.env.STRIPE_WEBHOOK_SECRET;
  if (!secret) return shop.send(res, 503, { error: 'Webhook not configured.' });
  const payload = await rawBody(req);
  if (!verify(payload, req.headers['stripe-signature'], secret)) return shop.send(res, 400, { error: 'Invalid signature.' });

  let event;
  try { event = JSON.parse(payload.toString('utf8')); } catch (e) { return shop.send(res, 400, { error: 'Invalid payload.' }); }
  const pi = event.data && event.data.object;

  try {
    if (event.type === 'payment_intent.succeeded' && pi) {
      const m = pi.metadata || {};
      if (m.tax_calculation) {
        await shop.stripe('POST', 'tax/transactions/create_from_calculation',
          { calculation: m.tax_calculation, reference: m.order_no || pi.id, expand: ['line_items'] }, 'tbwi-taxtx-' + pi.id);
      }
      const hook = process.env.ORDER_NOTIFY_WEBHOOK_URL;
      if (hook) {
        const items = String(m.items || '').split('|').filter(Boolean).map(s => {
          const [id, qty, price] = s.split(':'); const p = shop.PRODUCTS[id] || { name: id };
          return { id, name: p.name, qty: +qty, unit_price: (+price / 100).toFixed(2) };
        });
        const ship = pi.shipping || {};
        await fetch(hook, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            order_no: m.order_no, stripe_payment_intent: pi.id, paid_at: new Date(pi.created * 1000).toISOString(),
            name: m.customer_name, email: pi.receipt_email, phone: m.customer_phone,
            delivery: m.shipping_method === 'pickup' ? 'Local pickup' : 'Ship',
            shipping_address: m.shipping_method === 'ship' && ship.address ? [ship.name, ship.address.line1, ship.address.line2, ship.address.city, ship.address.state, ship.address.postal_code].filter(Boolean).join(', ') : '',
            billing_address: m.billing_address, items, notes: m.notes || '',
            subtotal: (+m.subtotal / 100).toFixed(2), shipping: (+m.shipping / 100).toFixed(2), tax: (+m.tax / 100).toFixed(2), total: (pi.amount_received / 100).toFixed(2)
          })
        }).catch(e => console.error('Order notify failed', e.message));
      }
    } else if (event.type === 'payment_intent.payment_failed' && pi) {
      console.warn('Payment failed', pi.id, pi.last_payment_error && pi.last_payment_error.code);
    }
  } catch (e) {
    console.error('Webhook handling error', e.message);
    return shop.send(res, 500, { error: 'Webhook handling failed.' });
  }
  return shop.send(res, 200, { received: true });
};
