"""Provision Stripe resources for MeetOnTrack Cloud. See cloud/README.md."""
import argparse
import os

import stripe

from billing import EVENTS


def price_id(api, product, lookup, interval, cents):
    found = api.prices.list({"lookup_keys": [lookup]}).data
    if not found:
        return api.prices.create({
            "product": product, "lookup_key": lookup, "currency": "usd", "unit_amount": cents,
            "recurring": {"interval": interval}, "tax_behavior": "exclusive",
        }).id
    price, = found
    if (price.product != product or price.currency != "usd" or price.unit_amount != cents
            or price.tax_behavior != "exclusive" or not price.recurring
            or price.recurring.interval != interval or price.recurring.interval_count != 1
            or price.recurring.usage_type != "licensed"):
        raise SystemExit("Existing price does not match the plan")
    return price.id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", help="Personal product ID")
    parser.add_argument("--personal-only", action="store_true")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--secret-file", help="Write the signing secret of a new webhook here (mode 0600)")
    args = parser.parse_args()
    key = os.environ.get("STRIPE_SECRET_KEY", "")
    if not (key.startswith(("sk_test_", "rk_test_")) or
            args.live and key.startswith(("sk_live_", "rk_live_"))):
        parser.error("Use a test key or explicitly allow a live key with --live")
    url = os.environ["CLOUD_URL"].rstrip("/") + "/stripe/webhook"
    if not url.startswith("https://"):
        parser.error("CLOUD_URL must use HTTPS")
    api = stripe.StripeClient(key).v1
    products = []
    ids = {}
    plans = {"personal": (args.product, 1900, 19000)}
    if not args.personal_only:
        # The portal cannot offer two monthly prices for the same product.
        team = args.product + "_team"
        if not api.products.list({"ids": [team]}).data:
            api.products.create({"id": team, "name": "MeetOnTrack Team"})
        plans["team"] = (team, 2500, 25000)
    for plan, (product, monthly, yearly) in plans.items():
        prices = []
        for interval, cents in (("month", monthly), ("year", yearly)):
            name = f"{plan}_{interval}"
            price = price_id(api, product, f"meetontrack_{args.product}_{name}", interval, cents)
            ids["STRIPE_PRICE_" + name.upper()] = price
            prices.append(price)
        quantity = {"enabled": True, "minimum": 2} if plan == "team" else {"enabled": False}
        products.append({"product": product, "prices": prices, "adjustable_quantity": quantity})

    configs = api.billing_portal.configurations
    config = next((c for c in configs.list().auto_paging_iter()
                   if c.metadata and "meetontrack" in c.metadata and c.metadata["meetontrack"] == args.product), None)
    updates = ["price"] if args.personal_only else ["price", "quantity"]
    params = {
        "metadata": {"meetontrack": args.product},
        "features": {
            "customer_update": {"enabled": True, "allowed_updates": ["address", "tax_id"]},
            "payment_method_update": {"enabled": True},
            "invoice_history": {"enabled": True},
            "subscription_cancel": {"enabled": True, "mode": "at_period_end"},
            "subscription_update": {"enabled": True, "default_allowed_updates": updates,
                                    "proration_behavior": "always_invoice", "products": products},
        },
    }
    portal = configs.update(config.id, {**params, "active": True}) if config else configs.create(params)
    ids["STRIPE_PORTAL_CONFIGURATION_ID"] = portal.id

    hooks = api.webhook_endpoints
    hook = next((h for h in hooks.list().auto_paging_iter() if h.url == url), None)
    if hook:
        hooks.update(hook.id, {"enabled_events": EVENTS, "disabled": False})
    else:
        hook = hooks.create({"url": url, "enabled_events": EVENTS})
        if args.secret_file:  # Stripe shows it only now.
            with open(os.open(args.secret_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
                file.write(hook.secret)
    ids["STRIPE_WEBHOOK_ENDPOINT_ID"] = hook.id
    for name, value in ids.items():
        print(f"{name}={value}")


if __name__ == "__main__":
    try:
        main()
    except stripe.StripeError as error:
        raise SystemExit(type(error).__name__) from None
