import { useEffect, useRef } from 'react';

import { newEventAlerts } from '../notificationPlan';
import { notifyActivity, notifyAlert } from '../notifications';

// Pops up a notification for every door or camera alert that appears while the app runs (SR-93).
// The first list after the app starts is only remembered, not announced: those alerts already
// existed and are on the Home screen. After that, an alert that clears and comes back is announced again.
export function useAlertNotifications(alerts, loaded) {
  const seenIds = useRef(null);

  useEffect(() => {
    if (!loaded) return;
    if (seenIds.current !== null) {
      for (const alert of newEventAlerts(alerts, seenIds.current)) notifyAlert(alert);
    }
    seenIds.current = new Set(alerts.map((alert) => alert.id));
  }, [alerts, loaded]);
}

// Pops up a notification for every activity message (door opened or closed, photos received) that
// arrives while the app runs. They are new by definition, so each one is announced once.
export function useActivityNotifications(activity) {
  const announced = useRef(new Set());

  useEffect(() => {
    // Oldest first, so the notifications appear in the order things happened
    for (const item of [...activity].reverse()) {
      if (announced.current.has(item.id)) continue;
      announced.current.add(item.id);
      notifyActivity(item);
    }
  }, [activity]);
}
