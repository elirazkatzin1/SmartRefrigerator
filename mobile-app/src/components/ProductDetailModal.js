import Ionicons from '@expo/vector-icons/Ionicons';
import { Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { CATEGORY_STYLES, NO_CATEGORY } from '../categories';
import {
  colors,
  describeExpiry,
  describeTimeInFridge,
  expiryColors,
  formatDay,
  formatProductName,
  getExpiryStatus,
  parseAddedAt,
  parseDay,
  spacing,
} from '../theme';

const EXPIRY_SOURCES = {
  estimated: 'Estimated from the product type',
  ocr: 'Read from the package',
  manual: 'Entered by you',
};

// One purchase of the product: how many, when it was put in the fridge, when it expires, and a pencil to
// edit it (EditItemModal)
function Purchase({ row, index, onEdit }) {
  const status = getExpiryStatus(row.expiration_date);
  const color = expiryColors[status];
  return (
    <View style={styles.purchase}>
      <View style={[styles.strip, { backgroundColor: color }]} />
      <View style={styles.purchaseBody}>
        <View style={styles.purchaseTop}>
          <Text style={styles.purchaseTitle}>Purchase {index + 1}</Text>
          <Text style={styles.purchaseQuantity}>×{row.quantity ?? 1}</Text>
        </View>
        <Text style={[styles.expiry, { color: status === 'unknown' ? colors.textMuted : color }]}>
          {describeExpiry(row)}
        </Text>
        {row.expiration_date && (
          <Text style={styles.detail}>
            Expires {formatDay(parseDay(row.expiration_date))}
            {row.expiration_source ? ` · ${EXPIRY_SOURCES[row.expiration_source] ?? ''}` : ''}
          </Text>
        )}
        <Text style={styles.detail}>
          Added {formatDay(parseAddedAt(row.added_at))} · {describeTimeInFridge(row.added_at)}
        </Text>
        <Text style={styles.detail}>
          {row.source === 'manual' ? 'Added by hand' : 'Seen by the cameras'}
          {row.confidence != null ? ` · ${Math.round(row.confidence * 100)}% sure` : ''}
        </Text>
      </View>
      <Pressable
        style={styles.edit}
        onPress={() => onEdit(row)}
        hitSlop={8}
        accessibilityLabel={`Edit purchase ${index + 1}`}
      >
        <Ionicons name="pencil" size={18} color={colors.primary} />
      </Pressable>
    </View>
  );
}

// A product's details, opened from the Fridge list: everything in the fridge of it, then each purchase
// (they can have different dates), expiring first. onEdit(row) edits one purchase
export default function ProductDetailModal({ group, onClose, onEdit }) {
  const insets = useSafeAreaInsets();
  if (!group) return null;
  const categoryKey = group.category ?? NO_CATEGORY;
  const style = CATEGORY_STYLES[categoryKey] ?? CATEGORY_STYLES[NO_CATEGORY];
  const purchases = group.rows.length;

  return (
    <Modal visible transparent animationType="slide" onRequestClose={onClose}>
      <View style={styles.backdrop}>
        <Pressable style={StyleSheet.absoluteFill} onPress={onClose} accessibilityLabel="Close" />
        <View style={[styles.sheet, { paddingBottom: insets.bottom + spacing.md }]}>
          <View style={styles.header}>
            <View style={[styles.icon, { backgroundColor: style.color }]}>
              <Ionicons name={style.icon} size={22} color="#fff" />
            </View>
            <View style={styles.headerText}>
              <Text style={styles.title} numberOfLines={1}>
                {formatProductName(group.product_name)}
              </Text>
              <Text style={styles.subtitle}>
                {[group.name_he, group.category ?? 'No category'].filter(Boolean).join(' · ')}
              </Text>
            </View>
            <Pressable onPress={onClose} hitSlop={8} accessibilityLabel="Close">
              <Ionicons name="close" size={24} color={colors.textMuted} />
            </Pressable>
          </View>

          <View style={styles.totals}>
            <View style={styles.total}>
              <Text style={styles.totalNumber}>{group.quantity}</Text>
              <Text style={styles.totalLabel}>{group.quantity === 1 ? 'unit' : 'units'} in the fridge</Text>
            </View>
            <View style={styles.total}>
              <Text style={styles.totalNumber}>{purchases}</Text>
              <Text style={styles.totalLabel}>{purchases === 1 ? 'purchase' : 'purchases'}</Text>
            </View>
          </View>

          <ScrollView contentContainerStyle={styles.purchases}>
            {group.rows.map((row, index) => (
              <Purchase key={row.id} row={row} index={index} onEdit={onEdit} />
            ))}
          </ScrollView>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(0,0,0,0.35)' },
  sheet: {
    maxHeight: '85%',
    paddingTop: spacing.md,
    borderTopLeftRadius: 16,
    borderTopRightRadius: 16,
    backgroundColor: colors.background,
  },
  header: { flexDirection: 'row', alignItems: 'center', gap: spacing.md, paddingHorizontal: spacing.md },
  icon: { width: 42, height: 42, borderRadius: 12, alignItems: 'center', justifyContent: 'center' },
  headerText: { flex: 1 },
  title: { fontSize: 20, fontWeight: '700', color: colors.text },
  subtitle: { fontSize: 14, color: colors.textMuted, marginTop: 2 },
  totals: { flexDirection: 'row', gap: spacing.sm, padding: spacing.md },
  total: {
    flex: 1,
    alignItems: 'center',
    paddingVertical: spacing.sm,
    borderRadius: 10,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
  },
  totalNumber: { fontSize: 22, fontWeight: '700', color: colors.primary },
  totalLabel: { fontSize: 12, color: colors.textMuted },
  purchases: { gap: spacing.sm, paddingHorizontal: spacing.md, paddingBottom: spacing.sm },
  purchase: {
    flexDirection: 'row',
    borderRadius: 10,
    overflow: 'hidden',
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
  },
  strip: { width: 6 },
  purchaseBody: { flex: 1, padding: spacing.md, gap: 2 },
  purchaseTop: { flexDirection: 'row', justifyContent: 'space-between' },
  purchaseTitle: { fontSize: 15, fontWeight: '600', color: colors.text },
  purchaseQuantity: { fontSize: 14, fontWeight: '600', color: colors.textMuted },
  expiry: { fontSize: 14, fontWeight: '700', marginTop: 2 },
  detail: { fontSize: 13, color: colors.textMuted },
  edit: {
    alignSelf: 'center',
    width: 36,
    height: 36,
    marginRight: spacing.sm,
    borderRadius: 18,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#EAF2FD',
  },
});
