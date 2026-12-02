import Ionicons from '@expo/vector-icons/Ionicons';
import { useRouter } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { eventUrl } from '../notifications';
import { colors, spacing } from '../theme';

const KINDS = {
  door_opened: { icon: 'exit-outline', title: 'Door opened' },
  door_closed: { icon: 'enter-outline', title: 'Door closed' },
  photos: { icon: 'camera-outline', title: 'Photos received' },
  inventory: { icon: 'swap-vertical-outline', title: 'Fridge updated' },
};

// "14:05" for today, otherwise "02/12 14:05"
function when(isoTime) {
  const time = new Date(isoTime);
  const clock = `${String(time.getHours()).padStart(2, '0')}:${String(time.getMinutes()).padStart(2, '0')}`;
  if (time.toDateString() === new Date().toDateString()) return clock;
  return `${String(time.getDate()).padStart(2, '0')}/${String(time.getMonth() + 1).padStart(2, '0')} ${clock}`;
}

// One past event on the Home screen: door opened or closed, photos received, what changed in the fridge.
// Photos and inventory changes open their door event's screen (SR-128)
export default function ActivityRow({ activity }) {
  const router = useRouter();
  const kind = KINDS[activity.kind] ?? { icon: 'ellipse-outline', title: 'Fridge' };
  const eventId = activity.event_id;
  return (
    <Pressable
      style={({ pressed }) => [styles.row, pressed && eventId && styles.pressed]}
      onPress={eventId ? () => router.push(eventUrl(eventId)) : undefined}
      disabled={!eventId}
      accessibilityRole={eventId ? 'button' : undefined}
    >
      <Ionicons name={kind.icon} size={20} color={colors.primary} />
      <View style={styles.body}>
        <View style={styles.header}>
          <Text style={styles.title}>{kind.title}</Text>
          <Text style={styles.time}>{when(activity.created_at)}</Text>
        </View>
        {activity.kind !== 'door_opened' && activity.kind !== 'door_closed' && (
          <Text style={styles.message}>{activity.message}</Text>
        )}
      </View>
      {eventId && <Ionicons name="chevron-forward" size={18} color={colors.textMuted} style={styles.chevron} />}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.md,
    paddingVertical: spacing.sm,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  body: { flex: 1, gap: 2 },
  header: { flexDirection: 'row', justifyContent: 'space-between', gap: spacing.sm },
  title: { fontSize: 15, fontWeight: '600', color: colors.text },
  time: { fontSize: 12, color: colors.textMuted },
  message: { fontSize: 14, color: colors.text },
  pressed: { opacity: 0.6 },
  chevron: { alignSelf: 'center' },
});
