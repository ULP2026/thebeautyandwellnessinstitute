// POST /api/checkout/quote: prices the bag (subtotal, shipping, sales tax) on the server.
'use strict';
const shop = require('../_lib/shop');

module.exports = shop.handler(['POST'], async (req, body) => shop.publicTotals(await shop.priceOrder(body, { strict: false })));
