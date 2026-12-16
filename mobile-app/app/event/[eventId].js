import { useLocalSearchParams } from 'expo-router';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { correctBox, correctProduct, deleteCorrection, getEvent, getProducts, markMissing } from '../../src/api/client';
import EventPhoto, { boxKey, CORRECTED_COLOR } from '../../src/components/EventPhoto';
import ProductPickerModal from '../../src/components/ProductPickerModal';
import { ErrorState, LoadingState } from '../../src/components/StateViews';
import { useApi } from '../../src/hooks/useApi';
import { colors, formatProductName, parseAddedAt, spacing } from '../../src/theme';

// How long a save error stays on screen
const ERROR_MS = 4000;
const CORRECTED = CORRECTED_COLOR;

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

// One detected product of the event: its name, how many, how sure the model was, the corrections of its
// boxes, and the "Wrong" button
function DetectionRow({ detection, nameHe, boxes, boxCorrections, productCorrection, disabled, onWrong, onUndo }) {
  const name = formatProductName(detection.product_name);
  const describe = (correction) =>
    correction.correct_product ? formatProductName(correction.correct_product) : 'Not a product';
  const corrected = boxCorrections.filter(Boolean);
  const allCorrected = productCorrection || (boxes.length > 0 && corrected.length === boxes.length);
  return (
    <View style={[styles.detection, (productCorrection || corrected.length > 0) && styles.detectionCorrected]}>
      <View style={styles.detectionBody}>
        <Text style={[styles.detectionName, allCorrected && styles.detectionNameWrong]} numberOfLines={1}>
          {name}
          {nameHe ? <Text style={styles.nameHe}> · {nameHe}</Text> : null}
        </Text>
        {productCorrection && <Text style={styles.correctedTo}>→ {describe(productCorrection)}</Text>}
        {boxes.map(({ image }, index) =>
          boxCorrections[index] ? (
            <Text key={index} style={styles.correctedTo}>
              Camera {image.camera_id}: → {describe(boxCorrections[index])}
            </Text>
          ) : null
        )}
        <Text style={styles.muted}>
          ×{detection.quantity} · {Math.round(detection.confidence * 100)}% sure · camera
          {detection.camera_ids.length > 1 ? 's' : ''} {detection.camera_ids.join(', ')}
        </Text>
      </View>
      <View style={styles.actions}>
        {productCorrection && (
          <Pressable onPress={onUndo} disabled={disabled} hitSlop={8} accessibilityLabel={`Undo the correction of ${name}`}>
            <Text style={styles.undo}>Undo</Text>
          </Pressable>
        )}
        <Pressable
          style={styles.wrongButton}
          onPress={onWrong}
          disabled={disabled}
          accessibilityLabel={`${name} is wrong`}
        >
          <Text style={styles.wrongText}>Wrong</Text>
        </Pressable>
      </View>
    </View>
  );
}

const NOT_A_PRODUCT = { label: 'Not a product', sub: 'Nothing there, or something the model does not know' };
const SOMETHING_ELSE = { label: 'Something else', sub: 'A product that is not in this list' };

// Door event screen (SR-128), opened from the "Fridge updated" / "Photos received" notification or the
// activity history: what changed in the fridge, each camera's photo with a tappable box on each detected
// product, and the detected products with a "Wrong" button. Tapping a box corrects that box only (of two
// yogurts, the one that is really cheese); "Something is missing here" marks a product the model missed
// on a photo. Corrections are kept to train the model; they don't change the fridge list.
export default function EventScreen() {
  const { eventId } = useLocalSearchParams();
  const loadEvent = useCallback(() => getEvent(eventId), [eventId]);
  const { data: event, loading, error, reload, setData } = useApi(loadEvent);
  const { data: products } = useApi(getProducts);
  const scrollRef = useRef(null);
  const photosY = useRef(0);
  // What the picker is open for: { type: 'box', image, detection } | { type: 'missing', image } |
  // { type: 'product', product }
  const [target, setTarget] = useState(null);
  // A product with several boxes whose "Wrong" was pressed: tap the box that is wrong
  const [highlight, setHighlight] = useState(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(null);

  useEffect(() => {
    if (!saveError) return;
    const timer = setTimeout(() => setSaveError(null), ERROR_MS);
    return () => clearTimeout(timer);
  }, [saveError]);

  const nameHe = useMemo(() => new Map((products ?? []).map((p) => [p.name, p.name_he])), [products]);
  const corrections = useMemo(() => event?.corrections ?? [], [event]);
  const boxCorrections = useMemo(
    () =>
      new Map(
        corrections.filter((c) => c.kind !== 'missing' && c.bbox).map((c) => [boxKey(c.analysis_id, c.bbox), c])
      ),
    [corrections]
  );
  const productCorrections = useMemo(
    () => new Map(corrections.filter((c) => c.analysis_id == null).map((c) => [c.detected_product, c])),
    [corrections]
  );
  // Every box of a product on the event's photos: [{ image, detection }]
  const boxesOf = (product) =>
    (event?.images ?? []).flatMap((image) =>
      (image.detections ?? []).filter((d) => d.class_name === product).map((detection) => ({ image, detection }))
    );

  // Runs a save; on failure shows the error and reloads the event to show what was really saved
  const save = async (action) => {
    setTarget(null);
    setSaving(true);
    try {
      await action();
    } catch (err) {
      setSaveError(err.message);
      reload({ silent: true });
    } finally {
      setSaving(false);
    }
  };

  const replaceCorrection = (saved, isSame) =>
    setData((current) => ({ ...current, corrections: [...current.corrections.filter((c) => !isSame(c)), saved] }));
  const removeCorrection = (correction) =>
    setData((current) => ({ ...current, corrections: current.corrections.filter((c) => c.id !== correction.id) }));

  const pick = (value) => {
    const current = target;
    save(async () => {
      if (current.type === 'box') {
        const { image, detection } = current;
        const saved = await correctBox(eventId, image.id, detection.bbox, value);
        const key = boxKey(image.id, detection.bbox);
        replaceCorrection(saved, (c) => c.kind !== 'missing' && c.bbox && boxKey(c.analysis_id, c.bbox) === key);
      } else if (current.type === 'missing') {
        const saved = await markMissing(eventId, current.image.id, value);
        replaceCorrection(saved, (c) => c.id === saved.id);
      } else {
        const saved = await correctProduct(eventId, current.product, value);
        replaceCorrection(saved, (c) => c.analysis_id == null && c.detected_product === current.product);
      }
    });
  };

  const undo = (correction) =>
    save(async () => {
      await deleteCorrection(eventId, correction.id);
      removeCorrection(correction);
    });

  const wrong = (product) => {
    const boxes = boxesOf(product);
    if (boxes.length === 0) setTarget({ type: 'product', product });
    else if (boxes.length === 1) setTarget({ type: 'box', ...boxes[0] });
    else {
      setHighlight(product);
      scrollRef.current?.scrollTo({ y: Math.max(photosY.current - spacing.sm, 0), animated: true });
    }
  };

  const pressBox = (image, detection) => {
    setHighlight(null);
    setTarget({ type: 'box', image, detection });
  };

  // The picker's title and options for what it is open for
  const pickerRequest = (() => {
    if (!target) return null;
    if (target.type === 'missing') {
      return {
        title: "What's missing?",
        subtitle: `A product the model didn't detect on camera ${target.image.camera_id}'s photo`,
        none: SOMETHING_ELSE,
      };
    }
    const detected = target.type === 'box' ? target.detection.class_name : target.product;
    const correction =
      target.type === 'box'
        ? boxCorrections.get(boxKey(target.image.id, target.detection.bbox))
        : productCorrections.get(target.product);
    return {
      title: 'What is it really?',
      subtitle: `Detected as ${formatProductName(detected)}${target.type === 'box' ? ` on camera ${target.image.camera_id}` : ''}`,
      exclude: detected,
      none: NOT_A_PRODUCT,
      // undefined: not corrected yet; null: corrected to "Not a product"
      current: correction?.correct_product,
      canUndo: Boolean(correction),
      correction,
    };
  })();

  if (loading) return <LoadingState message="Loading the door event..." />;
  if (error && !event) return <ErrorState error={error} onRetry={reload} />;

  const changes = describeChanges(event.changes);

  return (
    <>
      <ScrollView ref={scrollRef} contentContainerStyle={styles.container}>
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

        <View style={styles.photos} onLayout={(e) => (photosY.current = e.nativeEvent.layout.y)}>
          {highlight ? (
            <View style={styles.highlightBanner}>
              <Text style={styles.highlightText}>Tap the {formatProductName(highlight)} that’s wrong</Text>
              <Pressable onPress={() => setHighlight(null)} hitSlop={8}>
                <Text style={styles.highlightCancel}>Cancel</Text>
              </Pressable>
            </View>
          ) : (
            event.images.some((image) => image.detections?.length) && (
              <Text style={styles.muted}>Tap a box to correct it.</Text>
            )
          )}
          {saving && <Text style={styles.muted}>Saving...</Text>}
          {saveError && <Text style={styles.banner}>Couldn’t save: {saveError}</Text>}
          {event.images.map((image) => (
            <EventPhoto
              key={image.id}
              image={image}
              corrections={boxCorrections}
              missing={corrections.filter((c) => c.kind === 'missing' && c.analysis_id === image.id)}
              highlight={highlight}
              disabled={saving}
              onBoxPress={(detection) => pressBox(image, detection)}
              onMissing={() => {
                setHighlight(null);
                setTarget({ type: 'missing', image });
              }}
              onRemoveMissing={undo}
            />
          ))}
        </View>

        <Text style={styles.section}>Detected products</Text>
        {event.detections.length ? (
          <View style={styles.detections}>
            {event.detections.map((detection) => {
              const boxes = boxesOf(detection.product_name);
              return (
                <DetectionRow
                  key={detection.product_name}
                  detection={detection}
                  nameHe={nameHe.get(detection.product_name)}
                  boxes={boxes}
                  boxCorrections={boxes.map(({ image, detection: d }) => boxCorrections.get(boxKey(image.id, d.bbox)))}
                  productCorrection={productCorrections.get(detection.product_name)}
                  disabled={saving}
                  onWrong={() => wrong(detection.product_name)}
                  onUndo={() => undo(productCorrections.get(detection.product_name))}
                />
              );
            })}
          </View>
        ) : (
          <Text style={styles.muted}>The cameras didn’t detect any product.</Text>
        )}
        <Text style={styles.footnote}>
          Corrections teach the model to detect better. They don’t change the fridge list: to fix it, edit the
          product in the Fridge tab.
        </Text>
      </ScrollView>

      <ProductPickerModal
        request={pickerRequest}
        products={products ?? []}
        onPick={pick}
        onUndo={() => undo(pickerRequest.correction)}
        onClose={() => setTarget(null)}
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
  photos: { gap: spacing.md },
  highlightBanner: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
    padding: spacing.sm,
    borderRadius: 8,
    backgroundColor: '#FFFBEB',
    borderWidth: 1,
    borderColor: CORRECTED,
  },
  highlightText: { flex: 1, fontSize: 14, fontWeight: '600', color: CORRECTED },
  highlightCancel: { fontSize: 14, fontWeight: '600', color: colors.textMuted },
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
