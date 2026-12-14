// GET /api/checkout/config: public settings the checkout page needs.
'use strict';
const shop = require('../_lib/shop');

module.exports = shop.handler(['GET'], async () => ({
  configured: shop.isConfigured(),
  publishableKey: process.env.STRIPE_PUBLISHABLE_KEY || null,
  shipping: shop.shippingConfig(),
  taxEnabled: shop.taxEnabled(),
  clinic: shop.CLINIC
}));
