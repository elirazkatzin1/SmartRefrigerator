import Ionicons from '@expo/vector-icons/Ionicons';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { CATEGORIES, CATEGORY_STYLES, NO_CATEGORY } from '../categories';
import { hasStatus } from '../inventoryGroups';
import { colors, expiryColors, spacing } from '../theme';

// The categories that have items, in the app's order, then "No category"
function categoriesOf(items) {
  const present = new Set(items.map((item) => item.category ?? NO_CATEGORY));
  const known = CATEGORIES.filter((name) => present.has(name));
  const other = [...present].filter((name) => name !== NO_CATEGORY && !CATEGORIES.includes(name)).sort();
  return [...known, ...other, ...(present.has(NO_CATEGORY) ? [NO_CATEGORY] : [])];
}

// A small colored count, e.g. "2 expired"
function Badge({ status, count, label }) {
  if (!count) return null;
  return (
    <View style={[styles.badge, { backgroundColor: `${expiryColors[status]}26` }]}>
      <View style={[styles.badgeDot, { backgroundColor: expiryColors[status] }]} />
      <Text style={[styles.badgeText, { color: expiryColors[status] }]}>
        {count} {label}
      </Text>
    </View>
  );
}

function CategoryTile({ name, items, onPress }) {
  const style = CATEGORY_STYLES[name] ?? CATEGORY_STYLES[NO_CATEGORY];
  const units = items.reduce((sum, item) => sum + (item.quantity ?? 1), 0);
  const count = (status) => items.filter((group) => hasStatus(group, status)).length;
  const label = name === NO_CATEGORY ? 'No category' : name;
  return (
    <Pressable
      style={({ pressed }) => [
        styles.tile,
        { backgroundColor: `${style.color}14`, borderColor: `${style.color}59` },
        pressed && styles.pressed,
      ]}
      onPress={() => onPress(name)}
      accessibilityRole="button"
      accessibilityLabel={`${label}: ${items.length} products`}
    >
      <View style={[styles.icon, { backgroundColor: style.color }]}>
        <Ionicons name={style.icon} size={22} color="#fff" />
      </View>
      <Text style={[styles.name, { color: style.color }]} numberOfLines={1}>
        {label}
      </Text>
      <Text style={styles.count}>
        {items.length} {items.length === 1 ? 'product' : 'products'} · {units} {units === 1 ? 'unit' : 'units'}
      </Text>
      <View style={styles.badges}>
        <Badge status="expired" count={count('expired')} label="expired" />
        <Badge status="soon" count={count('soon')} label="soon" />
      </View>
    </Pressable>
  );
}

// items: the products, one per product with its purchases (inventoryGroups.groupByProduct).
// The Fridge screen's main view: a colored tile per category with how many products it has and how many
// are expiring soon or expired. Tapping a tile opens that category's list (onSelect(category))
export default function CategoryGrid({ items, onSelect }) {
  return (
    <View style={styles.grid}>
      {categoriesOf(items).map((name) => (
        <CategoryTile
          key={name}
          name={name}
          items={items.filter((item) => (item.category ?? NO_CATEGORY) === name)}
          onPress={onSelect}
        />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  grid: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', rowGap: spacing.sm },
  tile: {
    width: '48.5%',
    minHeight: 132,
    gap: spacing.xs,
    padding: spacing.md,
    borderRadius: 14,
    borderWidth: 1,
  },
  pressed: { opacity: 0.7 },
  icon: { width: 40, height: 40, borderRadius: 12, alignItems: 'center', justifyContent: 'center', marginBottom: 2 },
  name: { fontSize: 16, fontWeight: '700' },
  count: { fontSize: 13, color: colors.textMuted },
  badges: { flexDirection: 'row', flexWrap: 'wrap', gap: 4, marginTop: 2 },
  badge: { flexDirection: 'row', alignItems: 'center', gap: 4, paddingVertical: 2, paddingHorizontal: 6, borderRadius: 8 },
  badgeDot: { width: 6, height: 6, borderRadius: 3 },
  badgeText: { fontSize: 11, fontWeight: '700' },
});
