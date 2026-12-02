import { useLocalSearchParams } from 'expo-router';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Image, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { addCorrection, analysisImageUrl, deleteCorrection, getEvent, getProducts } from '../../src/api/client';
import ProductPickerModal from '../../src/components/ProductPickerModal';
import { ErrorState, LoadingState } from '../../src/components/StateViews';
import { useApi } from '../../src/hooks/useApi';
import { colors, formatProductName, parseAddedAt, spacing } from '../../src/theme';

// How long a save error stays on screen
const ERROR_MS = 4000;
// Until a photo has loaded and its real size is known. The ESP32-CAM frames are 4:3
const DEFAULT_ASPECT = 4 / 3;
const CORRECTED = '#D97706';

// "Added: Milk, Yogurt ×2" / "Taken out: Lemon", like the "Fridge updated" notification. Products the
// cameras just didn't see this time ("missing") are kept in the fridge, so they are not listed
function describeChanges(changes) {
  const added = [];
  const taken = [];
  for (const change of changes) {
    if (change.change === 'missing') continue;
    const delta = change.new_quantity - change.old_quantity;
    if (!delta) continue;
    const name = formatProductName(change.product_name);
    (delta > 0 ? added : taken).push(Math.abs(delta) > 1 ? `${name} ×${Math.abs(delta)}` : name);
  }
  return [added.length && `Added: ${added.join(', ')}`, taken.length && `Taken out: ${taken.join(', ')}`].filter(Boolean);
}

function describeTime(analyzedAt) {
  return parseAddedAt(analyzedAt).toLocaleString('en-GB', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
}

// One camera's photo, with the detected boxes drawn on it by the server
function CameraPhoto({ image }) {
  const [aspect, setAspect] = useState(DEFAULT_ASPECT);
  const [failed, setFailed] = useState(false);
  return (
    <View style={styles.photoBlock}>
      <Text style={styles.cameraTitle}>Camera {image.camera_id}</Text>
      {failed ? (
        <View style={[styles.photo, styles.photoMissing, { aspectRatio: aspect }]}>
          <Text style={styles.muted}>The photo could not be loaded</Text>
        </View>
      ) : (
        <Image
          source={{ uri: analysisImageUrl(image.id) }}
          style={[styles.photo, { aspectRatio: aspect }]}
          resizeMode="contain"
          onLoad={(event) => {
            const { width, height } = event.nativeEvent.source ?? {};
            if (width && height) setAspect(width / height);
          }}
          onError={() => setFailed(true)}
          accessibilityLabel={`Photo from camera ${image.camera_id}`}
        />
      )}
      {image.status === 'failed' && <Text style={styles.muted}>Not analyzed: {image.error ?? 'the analysis failed'}</Text>}
    </View>
  );
}

// One detected product: its name, how many, how sure the model was, and the "Wrong" button. A corrected
// product shows what it really is, and can be undone
function DetectionRow({ detection, correction, nameHe, saving, onWrong, onUndo }) {
  const name = formatProductName(detection.product_name);
  const correctedTo = correction
    ? correction.correct_product
      ? formatProductName(correction.correct_product)
      : 'Not a product'
    : null;
  return (
    <View style={[styles.detection, correction && styles.detectionCorrected]}>
      <View style={styles.detectionBody}>
        <Text style={[styles.detectionName, correction && styles.detectionNameWrong]} numberOfLines={1}>
          {name}
          {nameHe ? <Text style={styles.nameHe}> · {nameHe}</Text> : null}
        </Text>
        {correctedTo && <Text style={styles.correctedTo}>→ {correctedTo}</Text>}
        <Text style={styles.muted}>
          ×{detection.quantity} · {Math.round(detection.confidence * 100)}% sure · camera
          {detection.camera_ids.length > 1 ? 's' : ''} {detection.camera_ids.join(', ')}
        </Text>
      </View>
      {saving ? (
        <ActivityIndicator color={colors.primary} />
      ) : (
        <View style={styles.actions}>
          {correction && (
            <Pressable onPress={onUndo} hitSlop={8} accessibilityLabel={`Undo the correction of ${name}`}>
              <Text style={styles.undo}>Undo</Text>
            </Pressable>
          )}
          <Pressable
            style={styles.wrongButton}
            onPress={onWrong}
            accessibilityLabel={correction ? `Change the correction of ${name}` : `${name} is wrong`}
          >
            <Text style={styles.wrongText}>{correction ? 'Change' : 'Wrong'}</Text>
          </Pressable>
        </View>
      )}
    </View>
  );
}

// Door event screen (SR-128), opened from the "Fridge updated" / "Photos received" notification or the
// activity history: what changed in the fridge, each camera's photo with the detected boxes, and the
// detected products with a "Wrong" button to correct them. Corrections are kept to train the model;
// they don't change the fridge list.
export default function EventScreen() {
  const { eventId } = useLocalSearchParams();
  const loadEvent = useCallback(() => getEvent(eventId), [eventId]);
  const { data: event, loading, error, reload, setData } = useApi(loadEvent);
  const { data: products } = useApi(getProducts);
  // The detected product being corrected in the picker
  const [picking, setPicking] = useState(null);
  // The detected product whose correction is being saved
  const [saving, setSaving] = useState(null);
  const [saveError, setSaveError] = useState(null);

  useEffect(() => {
    if (!saveError) return;
    const timer = setTimeout(() => setSaveError(null), ERROR_MS);
    return () => clearTimeout(timer);
  }, [saveError]);

  const nameHe = useMemo(() => new Map((products ?? []).map((p) => [p.name, p.name_he])), [products]);
  const correctionOf = useMemo(
    () => new Map((event?.corrections ?? []).map((c) => [c.detected_product, c])),
    [event]
  );

  const pick = async (correctProduct) => {
    const detected = picking;
    setPicking(null);
    setSaving(detected);
    try {
      const saved = await addCorrection(eventId, detected, correctProduct);
      setData((current) => ({
        ...current,
        corrections: [...current.corrections.filter((c) => c.detected_product !== detected), saved],
      }));
    } catch (err) {
      setSaveError(err.message);
      reload({ silent: true });
    } finally {
      setSaving(null);
    }
  };

  const undo = async (correction) => {
    setSaving(correction.detected_product);
    try {
      await deleteCorrection(eventId, correction.id);
      setData((current) => ({ ...current, corrections: current.corrections.filter((c) => c.id !== correction.id) }));
    } catch (err) {
      setSaveError(err.message);
      reload({ silent: true });
    } finally {
      setSaving(null);
    }
  };

  if (loading) return <LoadingState message="Loading the door event..." />;
  if (error && !event) return <ErrorState error={error} onRetry={reload} />;

  const changes = describeChanges(event.changes);

  return (
    <>
      <ScrollView contentContainerStyle={styles.container}>
        <Text style={styles.time}>{describeTime(event.analyzed_at)}</Text>
        {event.timed_out && <Text style={styles.muted}>Not every camera sent a photo in time.</Text>}

        <View style={styles.card}>
          {event.error ? (
            <Text style={styles.errorText}>The fridge list was not updated: {event.error}</Text>
          ) : changes.length ? (
            changes.map((line) => (
              <Text key={line} style={styles.change}>
                {line}
              </Text>
            ))
          ) : (
            <Text style={styles.muted}>Nothing changed in the fridge.</Text>
          )}
        </View>

        {event.images.map((image) => (
          <CameraPhoto key={image.id} image={image} />
        ))}

        <Text style={styles.section}>Detected products</Text>
        {saveError && <Text style={styles.banner}>Couldn't save: {saveError}</Text>}
        {event.detections.length ? (
          <View style={styles.detections}>
            {event.detections.map((detection) => (
              <DetectionRow
                key={detection.product_name}
                detection={detection}
                correction={correctionOf.get(detection.product_name)}
                nameHe={nameHe.get(detection.product_name)}
                saving={saving === detection.product_name}
                onWrong={() => setPicking(detection.product_name)}
                onUndo={() => undo(correctionOf.get(detection.product_name))}
              />
            ))}
          </View>
        ) : (
          <Text style={styles.muted}>The cameras didn't detect any product.</Text>
        )}
        <Text style={styles.footnote}>
          Corrections teach the model to detect better. They don't change the fridge list: to fix it, edit the
          product in the Fridge tab.
        </Text>
      </ScrollView>

      <ProductPickerModal
        detected={picking}
        // undefined: not corrected yet; null: corrected to "Not a product"
        current={correctionOf.get(picking)?.correct_product}
        products={products ?? []}
        onPick={pick}
        onClose={() => setPicking(null)}
      />
    </>
  );
}

const styles = StyleSheet.create({
  container: { padding: spacing.md, gap: spacing.md },
  time: { fontSize: 20, fontWeight: '700', color: colors.text },
  card: {
    gap: spacing.xs,
    padding: spacing.md,
    borderRadius: 10,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
  },
  change: { fontSize: 15, color: colors.text },
  errorText: { fontSize: 14, color: colors.danger },
  photoBlock: { gap: spacing.xs },
  cameraTitle: { fontSize: 15, fontWeight: '600', color: colors.text },
  photo: { width: '100%', borderRadius: 10, backgroundColor: '#111827' },
  photoMissing: { alignItems: 'center', justifyContent: 'center', backgroundColor: colors.border },
  section: { fontSize: 18, fontWeight: '600', color: colors.text, marginTop: spacing.sm },
  banner: {
    padding: spacing.sm,
    borderRadius: 8,
    backgroundColor: '#FEF2F2',
    color: colors.danger,
    fontSize: 13,
  },
  detections: { gap: spacing.sm },
  detection: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
    padding: spacing.md,
    borderRadius: 10,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
  },
  detectionCorrected: { borderColor: CORRECTED, backgroundColor: '#FFFBEB' },
  detectionBody: { flex: 1, gap: 2 },
  detectionName: { fontSize: 16, fontWeight: '600', color: colors.text },
  detectionNameWrong: { color: colors.textMuted, textDecorationLine: 'line-through' },
  nameHe: { fontWeight: '400', color: colors.textMuted },
  correctedTo: { fontSize: 15, fontWeight: '600', color: CORRECTED },
  muted: { fontSize: 13, color: colors.textMuted },
  actions: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  undo: { fontSize: 14, fontWeight: '600', color: colors.textMuted },
  wrongButton: {
    paddingVertical: spacing.xs + 2,
    paddingHorizontal: spacing.md,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: colors.danger,
  },
  wrongText: { fontSize: 14, fontWeight: '600', color: colors.danger },
  footnote: { fontSize: 12, color: colors.textMuted, marginTop: spacing.sm },
});
