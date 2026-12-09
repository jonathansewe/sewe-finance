/**
 * Vertical bar chart (design canvas "Reports"): one bar per item, the amount
 * above it and a short label below. Bars are plain Views scaled to the
 * largest value, so they follow the theme like everything else.
 *
 * Screen readers get one sentence for the whole chart ("Food $412, …")
 * instead of a dozen unlabeled shapes (SPEC 9, accessibility).
 */

import { StyleSheet, Text, View } from 'react-native';

import { fonts } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

export type Bar = { key: string; label: string; value: number; display: string; color?: string };

const HEIGHT = 140;

export function BarChart({ bars, summary, testID }: { bars: Bar[]; summary: string; testID?: string }) {
  const { colors } = useTheme();
  const max = Math.max(1, ...bars.map((b) => b.value));
  return (
    <View accessible accessibilityRole="image" accessibilityLabel={summary} testID={testID}>
      <View style={styles.plot}>
        {bars.map((b) => (
          <View key={b.key} style={styles.column}>
            <Text numberOfLines={1} style={[styles.amount, { color: colors.text }]}>
              {b.display}
            </Text>
            <View
              testID={testID ? `${testID}-bar-${b.key}` : undefined}
              style={[
                styles.bar,
                {
                  height: Math.max(3, Math.round((b.value / max) * (HEIGHT - 24))),
                  backgroundColor: b.color ?? colors.accent,
                },
              ]}
            />
          </View>
        ))}
      </View>
      <View style={styles.labels}>
        {bars.map((b) => (
          <Text key={b.key} numberOfLines={1} style={[styles.label, { color: colors.muted }]}>
            {b.label}
          </Text>
        ))}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  plot: { flexDirection: 'row', alignItems: 'flex-end', gap: 8, height: HEIGHT },
  column: { flex: 1, alignItems: 'center', justifyContent: 'flex-end', gap: 6, minWidth: 0 },
  amount: { fontFamily: fonts.bodyBold, fontSize: 10 },
  bar: { width: '100%', borderTopLeftRadius: 8, borderTopRightRadius: 8, borderRadius: 4 },
  labels: { flexDirection: 'row', gap: 8, marginTop: 6 },
  label: { flex: 1, fontFamily: fonts.body, fontSize: 10, textAlign: 'center' },
});
