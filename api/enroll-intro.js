// api/enroll-intro.js
// Les Essais introductory offer: how every new member starts, on /les-essais/
// and /les-essais/readers/ (?from=readers sends a cancelled checkout back there).
//
//   - Today: $15 (one-time line item), immediate access to The Symposium,
//     the Essay Archive and the monthly live gathering.
//   - Recurring: the intro $49/month price (lookup key INTRO_PRICE_LOOKUP_KEY),
//     on a trial until the next calendar 1st. The coupon INTRO_COUPON_ID
//     ($15 off, 1 month, membership product only) makes that first renewal $34.
//     Then $49 on every 1st.
//   - International (outside US/CA/MX): $8/month shipping from the first renewal
//     ($42, then $57), added after checkout.
//
// Everything after checkout is the existing intro-15 path, unchanged:
// subscription metadata offer=intro-15 -> finalizeIntroSubscription (api/enroll-webhook.js
// and api/enroll-complete.js) moves trial_end to the 1st and adds intl shipping.
// Session metadata business=les-essais -> existing fulfillment webhook (tax project).

import {
  INTRO_OFFER, INTRO_AMOUNT_CENTS, INTRO_PRICE_LOOKUP_KEY, INTRO_COUPON_ID,
  INTL_SHIPPING_CENTS, MONTH_NAMES, businessTimeZone, nextFirst, isoMonth,
  siteUrlFromRequest, stripeGet, stripePost,
} from './_intro-billing.js';
import { DELAYED_PAYMENT_METHODS } from './_billing.js';
import { allowedShippingCountries } from './enroll.js';

const money = (cents) => '$' + (cents % 100 ? (cents / 100).toFixed(2) : String(cents / 100));

export function buildIntroParams({ now = new Date(), siteUrl, backPath = '/les-essais/', introPriceId, introRateCents, couponId, allowedCountries, intlShippingCents, timeZone = businessTimeZone() }) {
  const nowSec = Math.floor(now.getTime() / 1000);
  const first = nextFirst(now, timeZone); // first renewal: the next calendar 1st
  // Checkout needs a trial at least 48h out; the webhook moves it back to the 1st.
  const trialEnd = Math.max(first.unix, nowSec + 49 * 3600);
  const firstMonth = MONTH_NAMES[first.month - 1];
  const renewalCents = introRateCents - INTRO_AMOUNT_CENTS; // $34
  const ship = money(intlShippingCents);

  const p = new URLSearchParams();
  p.append('mode', 'subscription');
  p.append('adaptive_pricing[enabled]', 'false');
  DELAYED_PAYMENT_METHODS.forEach((m, i) => p.append('excluded_payment_method_types[' + i + ']', m));

  p.append('line_items[0][price_data][currency]', 'usd');
  p.append('line_items[0][price_data][product_data][name]', 'Les Essais — Introduction');
  p.append('line_items[0][price_data][product_data][description]',
    'Immediate access to The Symposium, the Essay Archive and the monthly live gathering. Counts toward your first full month.');
  p.append('line_items[0][price_data][unit_amount]', String(INTRO_AMOUNT_CENTS));
  p.append('line_items[0][quantity]', '1');

  p.append('line_items[1][price]', introPriceId);
  p.append('line_items[1][quantity]', '1');
  p.append('subscription_data[trial_end]', String(trialEnd));
  p.append('discounts[0][coupon]', couponId);

  const meta = {
    product: 'les-essais',
    offer: INTRO_OFFER,
    first_paid_issue_month: isoMonth(first.year, first.month),
    enrolled_at: new Date(nowSec * 1000).toISOString(),
  };
  for (const [k, v] of Object.entries(meta)) p.append('subscription_data[metadata][' + k + ']', v);
  p.append('metadata[business]', 'les-essais');
  p.append('metadata[offer]', INTRO_OFFER);
  p.append('metadata[first_paid_issue_month]', meta.first_paid_issue_month);

  p.append('phone_number_collection[enabled]', 'true');
  p.append('billing_address_collection', 'required');
  allowedCountries.forEach((c, i) => p.append('shipping_address_collection[allowed_countries][' + i + ']', c));

  p.append('success_url', siteUrl + '/api/enroll-complete?session_id={CHECKOUT_SESSION_ID}');
  p.append('cancel_url', siteUrl + backPath + '?checkout=cancelled#join');

  p.append('custom_text[submit][message]',
    'Today: ' + money(INTRO_AMOUNT_CENTS) + ' for immediate access to The Symposium, the Essay Archive and the monthly live gathering. ' +
    'On ' + firstMonth + ' 1 you pay ' + money(renewalCents) + ' (your ' + money(INTRO_AMOUNT_CENTS) + ' counts toward your first full month), ' +
    'which covers your first printed edition (' + firstMonth + '). Then ' + money(introRateCents) + ' on the 1st of each month. ' +
    'The period shown as free is the time until ' + firstMonth + ' 1. ' +
    'Outside the US, Canada and Mexico, shipping adds ' + ship + '/month starting ' + firstMonth + ' 1 (' +
    money(renewalCents + intlShippingCents) + ', then ' + money(introRateCents + intlShippingCents) + '). Cancel anytime.');
  p.append('custom_text[shipping_address][message]',
    'Shipping to the US, Canada and Mexico is included. Other supported destinations: ' + ship +
    '/month, starting with your ' + firstMonth + ' 1 payment (nothing extra today).');

  return { params: p, trialEnd, first };
}

export default async function handler(req, res) {
  const KEY = process.env.STRIPE_SECRET_KEY;
  const SITE_URL = siteUrlFromRequest(req);
  res.setHeader('Cache-Control', 'no-store');
  const fromReaders = /[?&]from=readers(&|$)/.test(req.url || '');
  const backPath = fromReaders ? '/les-essais/readers/' : '/les-essais/';
  const fail = () => { res.writeHead(302, { Location: SITE_URL + backPath + '?checkout=error#join' }); res.end(); };

  try {
    if (!KEY) throw new Error('Missing STRIPE_SECRET_KEY');
    if (process.env.INTRO_ENABLED === 'false') throw new Error('Intro offer disabled by INTRO_ENABLED=false');

    const pr = await stripeGet('prices?active=true&lookup_keys[]=' + encodeURIComponent(INTRO_PRICE_LOOKUP_KEY), KEY);
    const price = pr.ok && pr.data.data && pr.data.data[0];
    if (!price || price.currency !== 'usd' || !price.recurring || price.recurring.interval !== 'month' || price.unit_amount <= INTRO_AMOUNT_CENTS) {
      throw new Error('Intro price ' + INTRO_PRICE_LOOKUP_KEY + ' missing or invalid; refusing to sell');
    }
    const cp = await stripeGet('coupons/' + encodeURIComponent(INTRO_COUPON_ID), KEY);
    const coupon = cp.ok && cp.data;
    if (!coupon || !coupon.valid || coupon.amount_off !== INTRO_AMOUNT_CENTS || coupon.duration !== 'repeating' || coupon.duration_in_months !== 1) {
      throw new Error('Intro coupon ' + INTRO_COUPON_ID + ' missing or not $15 off for 1 month; refusing to sell');
    }

    const { params } = buildIntroParams({
      siteUrl: SITE_URL,
      backPath,
      introPriceId: price.id,
      introRateCents: price.unit_amount,
      couponId: coupon.id,
      allowedCountries: allowedShippingCountries(),
      intlShippingCents: INTL_SHIPPING_CENTS,
    });

    const { ok, data } = await stripePost('checkout/sessions', params, KEY);
    if (!ok || !data.url) {
      console.error('enroll-intro: checkout session creation failed', data);
      return fail();
    }
    res.writeHead(303, { Location: data.url });
    res.end();
  } catch (err) {
    console.error('enroll-intro error', err);
    fail();
  }
}
