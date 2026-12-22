import Ionicons from '@expo/vector-icons/Ionicons';
import { useState } from 'react';
import { Image, Pressable, StyleSheet, Text, View } from 'react-native';

import { analysisImageUrl } from '../api/client';
import { CATEGORY_STYLES, NO_CATEGORY } from '../categories';
import { colors, formatProductName, spacing } from '../theme';

// The ESP32-CAM frame size, until the photo has loaded and its real size is known
const DEFAULT_SIZE = { width: 800, height: 600 };
export const CORRECTED_COLOR = '#D97706';
const NOT_A_PRODUCT_COLOR = '#9CA3AF';

// The key of a detected box on a photo, to find its correction
export function boxKey(analysisId, bbox) {
  return `${analysisId}:${bbox.join(',')}`;
}

function area(detection) {
  const [x1, y1, x2, y2] = detection.bbox;
  return (x2 - x1) * (y2 - y1);
}

// One camera's photo of a door event (SR-128) with a tappable box on each detected product. The boxes are
// drawn here, not on the server, so each one can be tapped and shows its correction:
// - in its category's color as detected;
// - orange with "→ <product>" when corrected;
// - gray and dashed when marked "Not a product".
// highlight: a product name; its boxes stand out and the others fade, for picking which of several boxes of
// the same product is wrong. Under the photo: the products marked missing, and the button to mark one.
export default function EventPhoto({ image, corrections, missing, highlight, disabled, onBoxPress, onMissing, onRemoveMissing }) {
  const [size, setSize] = useState(DEFAULT_SIZE);
  const [width, setWidth] = useState(0);
  const [failed, setFailed] = useState(false);
  const scale = width / size.width;
  // Larger boxes first, so a small box inside a large one is on top and can be tapped
  const detections = [...(image.detections ?? [])].sort((a, b) => area(b) - area(a));

  return (
    <View style={styles.block}>
      <Text style={styles.cameraTitle}>Camera {image.camera_id}</Text>
      {failed ? (
        <View style={[styles.frame, styles.frameMissing, { aspectRatio: size.width / size.height }]}>
          <Text style={styles.muted}>The photo could not be loaded</Text>
        </View>
      ) : (
        <View
          style={[styles.frame, { aspectRatio: size.width / size.height }]}
          onLayout={(event) => setWidth(event.nativeEvent.layout.width)}
        >
          <Image
            source={{ uri: analysisImageUrl(image.id, { boxes: false }) }}
            style={StyleSheet.absoluteFill}
            resizeMode="contain"
            onLoad={(event) => {
              const { width: w, height: h } = event.nativeEvent.source ?? {};
              if (w && h) setSize({ width: w, height: h });
            }}
            onError={() => setFailed(true)}
            accessibilityLabel={`Photo from camera ${image.camera_id}`}
          />
          {width > 0 &&
            detections.map((detection) => {
              const [x1, y1, x2, y2] = detection.bbox;
              const correction = corrections.get(boxKey(image.id, detection.bbox));
              const notAProduct = correction?.kind === 'not_a_product';
              const color = correction
                ? notAProduct
                  ? NOT_A_PRODUCT_COLOR
                  : CORRECTED_COLOR
                : (CATEGORY_STYLES[detection.category] ?? CATEGORY_STYLES[NO_CATEGORY]).color;
              const highlighted = highlight === detection.class_name;
              const faded = highlight && !highlighted;
              const label = correction
                ? notAProduct
                  ? 'Not a product'
                  : `→ ${formatProductName(correction.correct_product)}`
                : formatProductName(detection.class_name);
              return (
                <Pressable
                  key={detection.bbox.join(',')}
                  disabled={disabled || faded}
                  onPress={() => onBoxPress(detection)}
                  accessibilityLabel={`${formatProductName(detection.class_name)}, tap to correct`}
                  style={[
                    styles.box,
                    {
                      left: x1 * scale,
                      top: y1 * scale,
                      width: (x2 - x1) * scale,
                      height: (y2 - y1) * scale,
                      borderColor: color,
                      borderWidth: highlighted ? 4 : 2,
                      borderStyle: notAProduct ? 'dashed' : 'solid',
                      opacity: faded ? 0.25 : 1,
                    },
                    highlighted && styles.boxHighlighted,
                  ]}
                >
                  <Text style={[styles.label, { backgroundColor: color }]} numberOfLines={1}>
                    {label}
                  </Text>
                </Pressable>
              );
            })}
        </View>
      )}
      {image.status === 'failed' && <Text style={styles.muted}>Not analyzed: {image.error ?? 'the analysis failed'}</Text>}

      {missing.length > 0 && (
        <View style={styles.chips}>
          {missing.map((correction) => (
            <View key={correction.id} style={styles.chip}>
              <Text style={styles.chipText}>
                Missing: {correction.correct_product ? formatProductName(correction.correct_product) : 'something else'}
              </Text>
              <Pressable
                onPress={() => onRemoveMissing(correction)}
                disabled={disabled}
                hitSlop={8}
                accessibilityLabel="Remove this missing product"
              >
                <Ionicons name="close" size={16} color={CORRECTED_COLOR} />
              </Pressable>
            </View>
          ))}
        </View>
      )}
      {!failed && image.status !== 'failed' && (
        <Pressable style={styles.missingButton} onPress={onMissing} disabled={disabled}>
          <Ionicons name="add-circle-outline" size={18} color={colors.primary} />
          <Text style={styles.missingText}>Something is missing here</Text>
        </Pressable>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  block: { gap: spacing.xs },
  cameraTitle: { fontSize: 15, fontWeight: '600', color: colors.text },
  frame: { width: '100%', borderRadius: 10, overflow: 'hidden', backgroundColor: '#111827' },
  frameMissing: { alignItems: 'center', justifyContent: 'center', backgroundColor: colors.border },
  box: { position: 'absolute', borderRadius: 4 },
  boxHighlighted: { backgroundColor: 'rgba(255,255,255,0.15)' },
  label: {
    alignSelf: 'flex-start',
    maxWidth: '100%',
    paddingHorizontal: 3,
    fontSize: 10,
    fontWeight: '700',
    color: '#FFFFFF',
    overflow: 'hidden',
  },
  muted: { fontSize: 13, color: colors.textMuted },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.xs },
  chip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.xs,
    paddingVertical: 4,
    paddingHorizontal: spacing.sm,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: CORRECTED_COLOR,
    backgroundColor: '#FFFBEB',
  },
  chipText: { fontSize: 13, fontWeight: '600', color: CORRECTED_COLOR },
  missingButton: { flexDirection: 'row', alignItems: 'center', gap: spacing.xs, alignSelf: 'flex-start', paddingVertical: 4 },
  missingText: { fontSize: 14, fontWeight: '600', color: colors.primary },
});
