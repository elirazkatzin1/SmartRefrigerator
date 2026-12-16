import { getExpiryStatus, parseAddedAt } from './theme';

// The inventory has a row per purchase (each with its own expiration date), so the same product can
// have several rows, e.g. eggs added on two door events. The Fridge screen shows one line per product:
//   { product_name, name_he, category, quantity (all its rows), expiration_date / expiration_source (of the
//     row that expires first), added_at (of the oldest row), rows (expiring first, then the oldest first) }

function byExpiryThenAdded(a, b) {
  if (a.expiration_date !== b.expiration_date) {
    if (!a.expiration_date) return 1;
    if (!b.expiration_date) return -1;
    return a.expiration_date.localeCompare(b.expiration_date);
  }
  return parseAddedAt(a.added_at) - parseAddedAt(b.added_at);
}

export function groupByProduct(items) {
  const byName = new Map();
  for (const item of items) {
    if (!byName.has(item.product_name)) byName.set(item.product_name, []);
    byName.get(item.product_name).push(item);
  }
  return [...byName.values()].map((rows) => {
    rows.sort(byExpiryThenAdded);
    const first = rows[0];
    const oldest = rows.reduce((a, b) => (parseAddedAt(b.added_at) < parseAddedAt(a.added_at) ? b : a));
    return {
      product_name: first.product_name,
      name_he: first.name_he,
      category: first.category,
      quantity: rows.reduce((sum, row) => sum + (row.quantity ?? 1), 0),
      expiration_date: first.expiration_date,
      expiration_source: first.expiration_source,
      added_at: oldest.added_at,
      rows,
    };
  });
}

// Whether any purchase of the product is in this expiry status ('fresh' | 'soon' | 'expired' | 'unknown'),
// so 2 expired eggs show up under "Expired" even if a newer box of eggs is fresh
export function hasStatus(group, status) {
  return group.rows.some((row) => getExpiryStatus(row.expiration_date) === status);
}
