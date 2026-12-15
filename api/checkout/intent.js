// POST /api/checkout/intent: validates the order and creates (or updates) the Stripe PaymentIntent.
// Card details never reach this server: the browser sends them straight to Stripe.
'use strict';
const shop = require('../_lib/shop');
const { ShopError, clean } = shop;

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const OPEN = ['requires_payment_method', 'requires_confirmation', 'requires_action'];

module.exports = shop.handler(['POST'], async (req, body) => {
  if (!shop.isConfigured()) throw new ShopError('Online checkout is not available right now. Please call us to order.', 503);

  const c = body.contact || {};
  const contact = { name: clean(c.name, 120), email: clean(c.email, 200).toLowerCase(), phone: clean(c.phone, 30) };
  if (!contact.name) throw new ShopError('Please enter your full name.');
  if (!EMAIL.test(contact.email)) throw new ShopError('Please enter a valid email address.');
  if (contact.phone.replace(/\D/g, '').length < 10) throw new ShopError('Please enter a valid phone number.');
  if (body.acceptTerms !== true) throw new ShopError('Please agree to the order terms to continue.');

  const order = await shop.priceOrder(body, { strict: true });
  const shipName = clean((body.shippingName || contact.name), 120);
  const shipAddr = order.method === 'ship' ? shop.normalizeAddress(body.shippingAddress, 'shipping') : null;
  const sameAsShip = order.method === 'ship' && body.billingSameAsShipping !== false;
  const billAddr = sameAsShip ? shipAddr : shop.normalizeAddress(body.billingAddress, 'billing');
  const billName = sameAsShip ? shipName : clean(body.billingName || contact.name, 120);
  const notes = clean(body.notes, 450);

  const meta = {
    items: order.items.map(it => it.id + ':' + it.qty + ':' + it.price).join('|'),
    shipping_method: order.method,
    subtotal: order.subtotal, shipping: order.shipping, tax: order.tax,
    tax_calculation: order.calculation || '',
    customer_name: contact.name, customer_phone: contact.phone,
    billing_name: billName,
    billing_address: [billAddr.line1, billAddr.line2, billAddr.city, billAddr.state + ' ' + billAddr.postal_code].filter(Boolean).join(', '),
    notes
  };
  const shipping = shipAddr
    ? { name: shipName, phone: contact.phone, address: shipAddr }
    : { name: contact.name, phone: contact.phone, address: shop.CLINIC.address };

  // Retry after a declined card: reuse the same PaymentIntent while it is still open.
  let pi = null;
  const prevId = typeof body.paymentIntentId === 'string' && /^pi_[A-Za-z0-9]+$/.test(body.paymentIntentId) ? body.paymentIntentId : null;
  if (prevId) {
    const prev = await shop.stripe('GET', 'payment_intents/' + prevId).catch(() => null);
    if (prev && OPEN.includes(prev.status) && prev.metadata && prev.metadata.order_no) {
      pi = await shop.stripe('POST', 'payment_intents/' + prevId, {
        amount: order.total, receipt_email: contact.email, shipping, metadata: Object.assign({}, meta, { order_no: prev.metadata.order_no })
      });
    }
  }
  if (!pi) {
    const orderNo = shop.orderNumber();
    const customer = await shop.stripe('POST', 'customers', {
      name: contact.name, email: contact.email, phone: contact.phone,
      address: billAddr, shipping: shipAddr ? { name: shipName, phone: contact.phone, address: shipAddr } : undefined,
      metadata: { source: 'tbwi_store' }
    });
    const key = typeof body.attemptKey === 'string' && /^[A-Za-z0-9-]{8,64}$/.test(body.attemptKey) ? 'tbwi-pi-' + body.attemptKey : undefined;
    pi = await shop.stripe('POST', 'payment_intents', {
      amount: order.total, currency: 'usd',
      automatic_payment_methods: { enabled: true },
      customer: customer.id, receipt_email: contact.email,
      description: 'TBWI Shop order ' + orderNo,
      shipping, metadata: Object.assign({}, meta, { order_no: orderNo })
    }, key);
  }

  return {
    clientSecret: pi.client_secret, paymentIntentId: pi.id, orderNo: pi.metadata.order_no,
    totals: shop.publicTotals(order)
  };
});
