import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useMemo } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';

import { getActivity } from '../../src/api/client';
import ActivityRow from '../../src/components/ActivityRow';
import AlertCard from '../../src/components/AlertCard';
import { EmptyState } from '../../src/components/StateViews';
import { useActivityNotifications, useAlertNotifications } from '../../src/hooks/useAlertNotifications';
import { useAlerts } from '../../src/hooks/useAlerts';
import { useApi } from '../../src/hooks/useApi';
import { useSettings } from '../../src/settings';
import { colors, spacing } from '../../src/theme';

// Greeting by the time of day
function greeting() {
  const hour = new Date().getHours();
  if (hour >= 5 && hour < 12) return 'Good morning';
  if (hour >= 12 && hour < 17) return 'Good afternoon';
  if (hour >= 17 && hour < 22) return 'Good evening';
  return 'Good night';
}

const CONNECTION = {
  connected: { color: '#16A34A', label: 'Live' },
  connecting: { color: colors.textMuted, label: 'Connecting...' },
  disconnected: { color: colors.danger, label: 'Offline, retrying' },
};

// The saved history and what arrived live since, without duplicates, newest first
function mergeActivity(history, live) {
  const byId = new Map();
  for (const item of [...(history ?? []), ...live]) byId.set(item.id, item);
  return [...byId.values()].sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
}

// Home screen: greeting, today's date, the live fridge alerts (SR-92) pinned on top, then the history
// of what happened: door opened and closed, photos received, products added and taken out
export default function HomeScreen() {
  const { alerts, status, loaded, activity } = useAlerts();
  useAlertNotifications(alerts, loaded);
  useActivityNotifications(activity);
  const history = useApi(getActivity);
  const { reload } = history;
  // Reload the history when coming back to the screen, and after a reconnect (to fill in what was missed)
  useFocusEffect(
    useCallback(() => {
      reload({ silent: true });
    }, [reload])
  );
  useEffect(() => {
    if (status === 'connected') reload({ silent: true });
  }, [status, reload]);
  const recent = useMemo(() => mergeActivity(history.data, activity), [history.data, activity]);
  // The name from the Profile screen (SR-95), if the user entered one
  const { name } = useSettings().settings;
  const connection = CONNECTION[status];
  const today = new Date().toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' });

  return (
    <ScrollView contentContainerStyle={styles.container}>
      <Text style={styles.greeting}>
        {greeting()}
        {name ? `, ${name}` : ''}!
      </Text>
      <Text style={styles.date}>{today}</Text>

      <View style={styles.sectionHeader}>
        <Text style={styles.section}>Notifications</Text>
        <View style={styles.connection}>
          <View style={[styles.dot, { backgroundColor: connection.color }]} />
          <Text style={[styles.connectionText, { color: connection.color }]}>{connection.label}</Text>
        </View>
      </View>

      {alerts.length > 0 ? (
        // Already sorted by the server, most severe first. Each one goes away once it is resolved
        <View style={styles.list}>
          {alerts.map((alert) => (
            <AlertCard key={alert.id} alert={alert} />
          ))}
        </View>
      ) : status === 'connected' && recent.length > 0 ? (
        <Text style={styles.allGood}>No alerts right now. The fridge looks fine.</Text>
      ) : status === 'connected' ? (
        <EmptyState icon="notifications-outline" title="No alerts right now" message="The fridge looks fine." />
      ) : status === 'connecting' ? (
        <EmptyState icon="notifications-outline" title="Loading alerts..." />
      ) : (
        <EmptyState
          icon="cloud-offline-outline"
          title="Can't reach the server"
          message="Alerts will appear once the connection is back."
        />
      )}

      {recent.length > 0 && (
        <>
          <Text style={[styles.section, styles.recentTitle]}>Recent activity</Text>
          <View>
            {recent.map((item) => (
              <ActivityRow key={item.id} activity={item} />
            ))}
          </View>
        </>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flexGrow: 1, padding: spacing.md },
  greeting: { fontSize: 26, fontWeight: '700', color: colors.text },
  date: { fontSize: 14, color: colors.textMuted, marginBottom: spacing.lg },
  sectionHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: spacing.sm,
  },
  section: { fontSize: 18, fontWeight: '600', color: colors.text },
  connection: { flexDirection: 'row', alignItems: 'center', gap: spacing.xs },
  dot: { width: 8, height: 8, borderRadius: 4 },
  connectionText: { fontSize: 12, fontWeight: '600' },
  list: { gap: spacing.sm },
  allGood: { fontSize: 14, color: colors.textMuted },
  recentTitle: { marginTop: spacing.lg, marginBottom: spacing.xs },
});
