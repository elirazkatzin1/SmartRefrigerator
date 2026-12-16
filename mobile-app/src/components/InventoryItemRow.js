import Ionicons from '@expo/vector-icons/Ionicons';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { CATEGORY_STYLES, NO_CATEGORY } from '../categories';
import {
  colors,
  describeExpiry,
  describeTimeInFridge,
  expiryColors,
  formatProductName,
  getExpiryStatus,
  spacing,
} from '../theme';

// One product in the Fridge list, all its purchases together (inventoryGroups.groupByProduct): a strip in
// its category's color, the name, total quantity, category, the expiry line (colored dot and text) of the
// purchase that expires first (SR-123), time in the fridge (SR-89) and how many purchases. Tapping it
// opens the product's details
export default function InventoryItemRow({ group, onOpen }) {
  const status = getExpiryStatus(group.expiration_date);
  const color = expiryColors[status];
  const categoryColor = (CATEGORY_STYLES[group.category] ?? CATEGORY_STYLES[NO_CATEGORY]).color;
  const purchases = group.rows.length;
  const name = formatProductName(group.product_name);

  return (
    <Pressable
      style={({ pressed }) => [styles.row, { borderColor: `${categoryColor}40` }, pressed && styles.pressed]}
      onPress={() => onOpen(group)}
      accessibilityRole="button"
      accessibilityLabel={`${name}, ${group.quantity} in the fridge`}
    >
      <View style={[styles.strip, { backgroundColor: categoryColor }]} />
      <View style={styles.body}>
        <View style={styles.topLine}>
          <Text style={styles.name} numberOfLines={1}>
            {name}
            {group.name_he ? <Text style={styles.nameHe}> · {group.name_he}</Text> : null}
          </Text>
          <Text style={styles.quantity}>×{group.quantity}</Text>
        </View>
        <Text style={styles.category}>{group.category ?? 'No category'}</Text>
        <View style={styles.expiryLine}>
          <View style={[styles.dot, { backgroundColor: color }]} />
          <Text style={[styles.expiry, { color: status === 'unknown' ? colors.textMuted : color }]}>
            {purchases > 1 && group.expiration_date ? 'First: ' : ''}
            {describeExpiry(group)}
          </Text>
        </View>
        <View style={styles.timeLine}>
          <Ionicons name="time-outline" size={13} color={colors.textMuted} />
          <Text style={styles.time}>
            {describeTimeInFridge(group.added_at)}
            {purchases > 1 ? ` · ${purchases} purchases` : ''}
          </Text>
        </View>
      </View>
      <Ionicons name="chevron-forward" size={20} color={colors.textMuted} style={styles.chevron} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    borderRadius: 10,
    overflow: 'hidden',
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
  },
  pressed: { opacity: 0.7 },
  strip: { width: 6 },
  body: { flex: 1, padding: spacing.md, gap: 2 },
  topLine: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  name: { flex: 1, fontSize: 16, fontWeight: '600', color: colors.text },
  nameHe: { fontWeight: '400', color: colors.textMuted },
  quantity: { fontSize: 14, fontWeight: '600', color: colors.textMuted },
  category: { fontSize: 13, color: colors.textMuted },
  expiryLine: { flexDirection: 'row', alignItems: 'center', gap: 6, marginTop: spacing.xs },
  dot: { width: 8, height: 8, borderRadius: 4 },
  expiry: { fontSize: 14, fontWeight: '700' },
  timeLine: { flexDirection: 'row', alignItems: 'center', gap: spacing.xs },
  time: { fontSize: 12, color: colors.textMuted },
  chevron: { alignSelf: 'center', marginRight: spacing.sm },
});
