import Ionicons from '@expo/vector-icons/Ionicons';
import { FlatList, Modal, Pressable, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { colors, formatProductName, spacing } from '../theme';

// Bottom sheet for picking a product on the door event screen (SR-128): what a detected box really is, or
// what the model missed on a photo.
//
// request: null (closed) or {
//   title, subtitle,
//   exclude: a product name not to offer (the one the model detected),
//   none: { label, sub }: the first option, picked as null ("Not a product" / "Something else"),
//   current: the product picked so far (null: the none option; undefined: nothing picked yet),
//   canUndo: show "Undo the correction", which calls onUndo
// }
// Calls onPick(productName or null).
export default function ProductPickerModal({ request, products, onPick, onUndo, onClose }) {
  const insets = useSafeAreaInsets();
  if (!request) return null;

  const options = [
    { key: 'none', value: null, label: request.none.label, sub: request.none.sub },
    ...products
      .filter((product) => product.name !== request.exclude)
      .map((product) => ({ key: product.name, value: product.name, label: formatProductName(product.name), sub: product.name_he })),
  ];

  return (
    <Modal visible transparent animationType="slide" onRequestClose={onClose}>
      <Pressable style={styles.backdrop} onPress={onClose}>
        {/* Inner Pressable keeps taps on the sheet from closing it */}
        <Pressable style={[styles.sheet, { paddingBottom: insets.bottom + spacing.md }]}>
          <View style={styles.header}>
            <View style={styles.headerText}>
              <Text style={styles.title}>{request.title}</Text>
              {request.subtitle && <Text style={styles.subtitle}>{request.subtitle}</Text>}
            </View>
            {request.canUndo && (
              <Pressable onPress={onUndo} hitSlop={8} style={styles.undo} accessibilityLabel="Undo the correction">
                <Ionicons name="arrow-undo" size={16} color={colors.danger} />
                <Text style={styles.undoText}>Undo</Text>
              </Pressable>
            )}
          </View>
          <FlatList
            data={options}
            keyExtractor={(option) => option.key}
            renderItem={({ item: option }) => {
              const selected = request.current !== undefined && option.value === request.current;
              return (
                <Pressable style={styles.option} onPress={() => onPick(option.value)}>
                  <View style={styles.optionBody}>
                    <Text style={[styles.optionText, selected && styles.optionSelected]}>{option.label}</Text>
                    {option.sub && <Text style={styles.optionSub}>{option.sub}</Text>}
                  </View>
                  {selected && <Ionicons name="checkmark" size={20} color={colors.primary} />}
                </Pressable>
              );
            }}
          />
        </Pressable>
      </Pressable>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(0,0,0,0.35)' },
  sheet: {
    maxHeight: '75%',
    paddingTop: spacing.md,
    borderTopLeftRadius: 16,
    borderTopRightRadius: 16,
    backgroundColor: colors.surface,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.md,
    paddingHorizontal: spacing.md,
    marginBottom: spacing.sm,
  },
  headerText: { flex: 1 },
  title: { fontSize: 18, fontWeight: '700', color: colors.text },
  subtitle: { fontSize: 14, color: colors.textMuted, marginTop: 2 },
  undo: { flexDirection: 'row', alignItems: 'center', gap: 4, paddingTop: 2 },
  undoText: { fontSize: 14, fontWeight: '600', color: colors.danger },
  option: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: spacing.md,
    paddingHorizontal: spacing.md,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.border,
  },
  optionBody: { flex: 1, gap: 2 },
  optionText: { fontSize: 16, color: colors.text },
  optionSelected: { color: colors.primary, fontWeight: '600' },
  optionSub: { fontSize: 13, color: colors.textMuted },
});
