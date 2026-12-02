import Ionicons from '@expo/vector-icons/Ionicons';
import { FlatList, Modal, Pressable, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { colors, formatProductName, spacing } from '../theme';

// "What is it really?" bottom sheet for correcting a detection (SR-128): the catalog products, and
// "Not a product" for a detection of something that isn't one. Calls onPick(productName), or
// onPick(null) for "Not a product". detected = the product the model saw; current = the correction so far.
export default function ProductPickerModal({ detected, current, products, onPick, onClose }) {
  const insets = useSafeAreaInsets();
  if (!detected) return null;

  const options = [
    { key: 'none', value: null, label: 'Not a product', sub: 'Nothing there, or something the model does not know' },
    ...products
      .filter((product) => product.name !== detected)
      .map((product) => ({ key: product.name, value: product.name, label: formatProductName(product.name), sub: product.name_he })),
  ];

  return (
    <Modal visible transparent animationType="slide" onRequestClose={onClose}>
      <Pressable style={styles.backdrop} onPress={onClose}>
        {/* Inner Pressable keeps taps on the sheet from closing it */}
        <Pressable style={[styles.sheet, { paddingBottom: insets.bottom + spacing.md }]}>
          <Text style={styles.title}>What is it really?</Text>
          <Text style={styles.subtitle}>Detected as {formatProductName(detected)}</Text>
          <FlatList
            data={options}
            keyExtractor={(option) => option.key}
            renderItem={({ item: option }) => {
              const selected = current !== undefined && option.value === current;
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
  title: { fontSize: 18, fontWeight: '700', color: colors.text, paddingHorizontal: spacing.md },
  subtitle: {
    fontSize: 14,
    color: colors.textMuted,
    paddingHorizontal: spacing.md,
    marginTop: 2,
    marginBottom: spacing.sm,
  },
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
