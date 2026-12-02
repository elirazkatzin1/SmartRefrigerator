import Ionicons from '@expo/vector-icons/Ionicons';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';

import { colors, spacing } from '../theme';

// One line in the Favorites or Suggestions tab of the shopping list (SR-129). Tapping it adds the item
// to the list; once it is on the list it shows "On the list" and can't be added again. An optional
// star on the right (Favorites) removes it from the favorites.
export default function QuickAddRow({ name, detail, onList, adding, onAdd, onUnstar }) {
  return (
    <View style={styles.row}>
      <Pressable
        style={styles.main}
        onPress={onAdd}
        disabled={onList || adding}
        accessibilityRole="button"
        accessibilityState={{ disabled: onList || adding }}
        accessibilityLabel={onList ? `${name} is on the list` : `Add ${name} to the list`}
      >
        <View style={[styles.icon, onList && styles.iconOnList]}>
          {adding ? (
            <ActivityIndicator size="small" color={colors.primary} />
          ) : (
            <Ionicons name={onList ? 'checkmark' : 'add'} size={20} color={onList ? '#16A34A' : colors.primary} />
          )}
        </View>
        <View style={styles.body}>
          <Text style={styles.name} numberOfLines={2}>
            {name}
          </Text>
          {(onList || detail) && (
            <Text style={styles.detail} numberOfLines={1}>
              {onList ? 'On the list' : detail}
            </Text>
          )}
        </View>
      </Pressable>
      {onUnstar && (
        <Pressable style={styles.star} onPress={onUnstar} hitSlop={8} accessibilityLabel={`Remove ${name} from favorites`}>
          <Ionicons name="star" size={20} color={colors.star} />
        </Pressable>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingRight: spacing.md,
    borderRadius: 10,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
  },
  main: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
    paddingVertical: spacing.md,
    paddingLeft: spacing.md,
  },
  icon: {
    width: 30,
    height: 30,
    borderRadius: 15,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#EAF2FD',
  },
  iconOnList: { backgroundColor: '#DCFCE7' },
  body: { flex: 1, gap: 2 },
  name: { fontSize: 16, color: colors.text },
  detail: { fontSize: 13, color: colors.textMuted },
  star: { padding: spacing.xs },
});
