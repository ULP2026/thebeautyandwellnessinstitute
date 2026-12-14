# TBWI Shop: payment setup

The store (`/store`), checkout (`/checkout`) and order confirmation (`/order-confirmation`) pages take payment through Stripe.
Card details are entered in Stripe's secure fields and go straight to Stripe. They never reach the TBWI server.

## 1. Add the Stripe keys in Vercel

Vercel > thebeautyandwellnessinstitute > Settings > Environment Variables. Add these for Production and Preview, then redeploy:

| Variable | Where to find it | Required |
| --- | --- | --- |
| `STRIPE_SECRET_KEY` | Stripe Dashboard > Developers > API keys (`sk_test_...` or `sk_live_...`) | Yes |
| `STRIPE_PUBLISHABLE_KEY` | Same page (`pk_test_...` or `pk_live_...`) | Yes |
| `STRIPE_WEBHOOK_SECRET` | From step 2 (`whsec_...`) | Yes |
| `STRIPE_TAX_ENABLED` | `true` to charge sales tax with Stripe Tax (turn on Stripe Tax and add your Florida registration in Stripe first) | No, default off |
| `STRIPE_TAX_CODE` | Stripe product tax code for the supplements | No, default `txcd_99999999` (general goods) |
| `SHOP_SHIPPING_FLAT_CENTS` | Flat shipping fee in cents | No, default `695` ($6.95) |
| `SHOP_FREE_SHIPPING_MIN_CENTS` | Free shipping threshold in cents | No, default `7500` ($75) |
| `SHOP_LOCAL_PICKUP` | `false` to turn off clinic pickup | No, default on |
| `ORDER_NOTIFY_WEBHOOK_URL` | Optional URL that receives each paid order as JSON, for example a GoHighLevel inbound webhook | No |

Until the two Stripe keys are set, the checkout page tells customers to call the clinic instead of showing a payment form.

## 2. Add the webhook in Stripe

Stripe Dashboard > Developers > Webhooks > Add endpoint:

- URL: `https://thebeautyandwellnessinstitute.com/api/stripe-webhook`
- Events: `payment_intent.succeeded`, `payment_intent.payment_failed`

Copy the signing secret into `STRIPE_WEBHOOK_SECRET`.

## 3. Turn on emails in Stripe

- Settings > Customer emails: turn on **Successful payments** so customers get a receipt.
- Settings > Team and security > your profile > Notifications: turn on **Successful payments** so the clinic is emailed for every order.

## 4. Test before going live

With test keys (`sk_test_`, `pk_test_`), use card `4242 4242 4242 4242`, any future date, any CVC and any ZIP.
`4000 0000 0000 0002` tests a declined card. Test orders show up under Stripe Dashboard > Payments.

## Where orders show up

Each order appears in Stripe > Payments, with the order number (`TBWI-YYMMDD-XXXXXX`), items, delivery method,
shipping address, billing address, phone and notes in the payment's metadata. A Stripe customer record is created for each buyer.

## Prices and products

Prices are set on the server in `api/_lib/shop.js` (in cents), and the browser's prices are never trusted.
When you change a price or add a product, update it there and in `design/canvas/TBWI-Store.html`, then rebuild the store.
