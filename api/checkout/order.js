// GET /api/checkout/order?payment_intent=pi_...&client_secret=...: the order confirmation.
// The client secret proves the caller is the buyer who placed this order.
'use strict';
const crypto = require('crypto');
const shop = require('../_lib/shop');
const { ShopError } = shop;

function same(a, b) {
  const x = Buffer.from(String(a)), y = Buffer.from(String(b));
  return x.length === y.length && crypto.timingSafeEqual(x, y);
}

module.exports = shop.handler(['GET'], async (req) => {
  const q = new URL(req.url, 'http://x').searchParams;
  const id = q.get('payment_intent') || '', secret = q.get('client_secret') || '';
  if (!/^pi_[A-Za-z0-9]+$/.test(id) || !secret) throw new ShopError('Order not found.', 404);
  const pi = await shop.stripe('GET', 'payment_intents/' + id, { expand: ['latest_charge'] });
  if (!same(pi.client_secret, secret)) throw new ShopError('Order not found.', 404);

  const m = pi.metadata || {};
  const items = String(m.items || '').split('|').filter(Boolean).map(s => {
    const [pid, qty, price] = s.split(':'); const p = shop.PRODUCTS[pid] || { name: pid, unit: '', img: '', brand: '' };
    return { id: pid, name: p.name, brand: p.brand, unit: p.unit, img: p.img, qty: +qty, price: +price, amount: +qty * +price };
  });
  const ch = pi.latest_charge && typeof pi.latest_charge === 'object' ? pi.latest_charge : null;
  const card = ch && ch.payment_method_details && ch.payment_method_details.card;
  return {
    orderNo: m.order_no, status: pi.status, created: pi.created,
    email: pi.receipt_email, name: m.customer_name, phone: m.customer_phone,
    shippingMethod: m.shipping_method, shippingAddress: m.shipping_method === 'ship' && pi.shipping ? pi.shipping : null,
    billingName: m.billing_name, billingAddress: m.billing_address,
    items, subtotal: +m.subtotal || 0, shipping: +m.shipping || 0, tax: +m.tax || 0, total: pi.amount_received || pi.amount,
    payment: card ? { brand: card.brand, last4: card.last4 } : (ch && ch.payment_method_details ? { type: ch.payment_method_details.type } : null),
    receiptUrl: ch ? ch.receipt_url : null,
    error: pi.last_payment_error ? pi.last_payment_error.message : null,
    clinic: shop.CLINIC
  };
});
