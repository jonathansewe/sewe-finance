/**
 * Pick one option from a wrapping row of pills (radio buttons).
 *
 * Like Segmented, but the pills wrap onto new lines, so it fits lists of
 * any length: CSV column names, date formats, accounts.
 */

import { Pressable, StyleSheet, Text, View } from 'react-native';

import { fonts, size } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

type Props<T extends string | number> = {
  label: string;
  options: { value: T; label: string }[];
  value: T | null;
  onChange: (value: T) => void;
  testID?: string;
};

export function ChipPicker<T extends string | number>({
  label,
  options,
  value,
  onChange,
  testID,
}: Props<T>) {
  const { colors } = useTheme();
  return (
    <View style={styles.field}>
      <Text style={[styles.label, { color: colors.muted }]}>{label}</Text>
      <View accessibilityRole="radiogroup" accessibilityLabel={label} style={styles.row}>
        {options.map((option) => {
          const selected = option.value === value;
          return (
            <Pressable
              key={String(option.value)}
              onPress={() => onChange(option.value)}
              accessibilityRole="radio"
              accessibilityState={{ checked: selected }}
              testID={testID ? `${testID}-${option.value}` : undefined}
              style={[
                styles.chip,
                { backgroundColor: selected ? colors.accent : colors.chip },
              ]}
            >
              <Text
                numberOfLines={1}
                style={[styles.text, { color: selected ? colors.onAccent : colors.chipText }]}
              >
                {option.label}
              </Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  field: { gap: 6 },
  label: { fontFamily: fonts.bodySemi, fontSize: size.tiny },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  chip: {
    minHeight: 44,
    maxWidth: '100%',
    paddingHorizontal: 14,
    borderRadius: 999,
    justifyContent: 'center',
  },
  text: { fontFamily: fonts.bodySemi, fontSize: size.small },
});
