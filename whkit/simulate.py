"""Generate realistic synthetic tables matching bigquery-public-data.thelook_ecommerce schema."""

from __future__ import annotations

from typing import Dict
import numpy as np
import pandas as pd

from whkit.config import (
    BROWSER_PROBS,
    BROWSERS,
    CATEGORIES,
    COUNTRIES,
    N_PRODUCTS,
    N_SESSIONS,
    N_USERS,
    SEED,
    TRAFFIC_PROBS,
    TRAFFIC_SOURCES,
)


def generate_thelook_tables(
    n_users: int = N_USERS,
    n_products: int = N_PRODUCTS,
    n_sessions: int = N_SESSIONS,
    seed: int = SEED,
) -> Dict[str, pd.DataFrame]:
    """Build raw_users, raw_products, raw_order_items (with planted duplicates), and raw_events."""
    rng = np.random.default_rng(seed)

    # 1. raw_users
    user_ids = np.arange(1, n_users + 1)
    signup_start = pd.Timestamp("2023-01-01")
    signup_offsets = rng.integers(0, 480, size=n_users)
    signup_ts = [signup_start + pd.Timedelta(days=int(d)) for d in signup_offsets]

    users_df = pd.DataFrame(
        {
            "id": user_ids,
            "traffic_source": rng.choice(TRAFFIC_SOURCES, size=n_users, p=TRAFFIC_PROBS),
            "country": rng.choice(COUNTRIES, size=n_users),
            "gender": rng.choice(["F", "M"], size=n_users),
            "age": np.clip(rng.normal(34, 11, n_users).round().astype(int), 18, 72),
            "created_at": [t.strftime("%Y-%m-%d %H:%M:%S") for t in signup_ts],
        }
    )

    # 2. raw_products
    cats = rng.choice(CATEGORIES, size=n_products)
    depts = np.where(rng.random(n_products) < 0.52, "Women", "Men")
    retail = np.round(rng.uniform(18.0, 195.0, size=n_products), 2)
    cost = np.round(retail * rng.uniform(0.38, 0.62, size=n_products), 2)
    products_df = pd.DataFrame(
        {
            "id": np.arange(1, n_products + 1),
            "category": cats,
            "brand": [f"Brand_{i % 45:02d}" for i in range(n_products)],
            "department": depts,
            "retail_price": retail,
            "cost": cost,
        }
    )

    # Return propensity by category (Jeans & Footwear higher return rate; Accessories lower)
    cat_return_prob = {
        "Footwear": 0.16,
        "Jeans": 0.14,
        "Outerwear & Coats": 0.12,
        "Tops & Tees": 0.10,
        "Active": 0.08,
        "Accessories": 0.04,
    }
    # Channel repeat multiplier for realistic LTV divergence (Organic/Email higher retention than Display)
    channel_repeat_prob = {
        "Organic": 0.42,
        "Email": 0.39,
        "Search": 0.30,
        "Facebook": 0.24,
        "Display": 0.16,
    }

    # 3. Clickstream raw_events & purchase-linked raw_order_items
    event_rows = []
    order_item_rows = []
    sess_browsers = rng.choice(BROWSERS, size=n_sessions, p=BROWSER_PROBS)
    sess_users = rng.integers(1, n_users + 1, size=n_sessions)

    order_id_seq = 10_001
    item_id_seq = 100_001

    user_signup_map = dict(zip(user_ids, signup_ts))
    user_source_map = dict(zip(user_ids, users_df["traffic_source"]))

    for s_idx in range(n_sessions):
        uid = int(sess_users[s_idx])
        browser = str(sess_browsers[s_idx])
        tsrc = str(user_source_map[uid])
        base_ts = user_signup_map[uid] + pd.Timedelta(days=int(rng.integers(0, 360)), hours=int(rng.integers(0, 24)))
        raw_sid = f"raw_sess_{s_idx}"

        is_mobile = "Mobile" in browser
        p_product = 0.78 if not is_mobile else 0.72
        p_cart = 0.44 if not is_mobile else 0.38
        # Mobile checkout bottleneck: sharper cart->purchase drop-off on Mobile browsers
        p_purchase = (0.56 if not is_mobile else 0.33) * (1.15 if tsrc in ("Email", "Organic") else 0.95)

        t_curr = base_ts
        event_rows.append((uid, raw_sid, t_curr.strftime("%Y-%m-%d %H:%M:%S"), "home", tsrc, browser))

        if rng.random() < p_product:
            t_curr += pd.Timedelta(minutes=int(rng.integers(1, 7)))
            event_rows.append((uid, raw_sid, t_curr.strftime("%Y-%m-%d %H:%M:%S"), "product", tsrc, browser))

            if rng.random() < p_cart:
                t_curr += pd.Timedelta(minutes=int(rng.integers(1, 8)))
                event_rows.append((uid, raw_sid, t_curr.strftime("%Y-%m-%d %H:%M:%S"), "cart", tsrc, browser))

                if rng.random() < p_purchase:
                    t_curr += pd.Timedelta(minutes=int(rng.integers(1, 6)))
                    event_rows.append((uid, raw_sid, t_curr.strftime("%Y-%m-%d %H:%M:%S"), "purchase", tsrc, browser))

                    # Generate 1-2 order items for this purchase + optional repeat orders up to 12 months
                    n_orders_chain = 1
                    while n_orders_chain <= 4 and rng.random() < channel_repeat_prob[tsrc]:
                        n_orders_chain += 1

                    ord_ts = t_curr
                    for rep_idx in range(n_orders_chain):
                        if rep_idx > 0:
                            ord_ts = ord_ts + pd.Timedelta(days=int(rng.integers(25, 95)))
                        if ord_ts > pd.Timestamp("2025-06-30"):
                            break
                        oid = order_id_seq
                        order_id_seq += 1
                        n_items = int(rng.choice([1, 2], p=[0.68, 0.32]))
                        for _ in range(n_items):
                            pid = int(rng.integers(1, n_products + 1))
                            cat = str(products_df.iloc[pid - 1]["category"])
                            price = float(products_df.iloc[pid - 1]["retail_price"])
                            r_roll = rng.random()
                            if r_roll < 0.08:
                                status = "Cancelled"
                            elif r_roll < 0.08 + cat_return_prob[cat]:
                                status = "Returned"
                            else:
                                status = "Complete"
                            order_item_rows.append(
                                (
                                    item_id_seq,
                                    oid,
                                    uid,
                                    pid,
                                    status,
                                    ord_ts.strftime("%Y-%m-%d %H:%M:%S"),
                                    price,
                                )
                            )
                            item_id_seq += 1

    events_df = pd.DataFrame(
        event_rows,
        columns=["user_id", "session_id", "created_at", "event_type", "traffic_source", "browser"],
    )
    order_items_df = pd.DataFrame(
        order_item_rows,
        columns=["id", "order_id", "user_id", "product_id", "status", "created_at", "sale_price"],
    )

    # Plant 12 duplicate order_item_id rows to test QUALIFY/ROW_NUMBER deduplication
    if len(order_items_df) > 20:
        dups = order_items_df.iloc[:12].copy()
        order_items_df = pd.concat([order_items_df, dups], ignore_index=True)

    return {
        "raw_users": users_df,
        "raw_products": products_df,
        "raw_order_items": order_items_df,
        "raw_events": events_df,
    }
