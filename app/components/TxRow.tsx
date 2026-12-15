/**
 * One transaction line: description, date and category chip on the left,
 * amount on the right.
 *
 * Money in gets a "+" and the accent color; money out uses the normal text
 * color (the minus sign is enough). A badge marks rows the import preview
 * found already imported. With `onPress` the row is a button (open the
 * category picker); with `selected` defined it shows a checkbox (select mode).
 */

import { Pressable, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import type { Currency } from '@/lib/api';
import { formatDay, formatMoney } from '@/lib/money';
import { fonts, size } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

type Props = {
  description: string;
  postedOn: string;
  amountCents: number; // minor units of `currency`
  currency?: Currency; // default USD
  badge?: string;
  category?: { label: string; color: string | null };
  onPress?: () => void;
  selected?: boolean;
  last?: boolean;
  testID?: string;
};

export function TxRow(props: Props) {
  const { description, postedOn, amountCents, badge, category, onPress, selected, last, testID } =
    props;
  const currency = props.currency ?? 'USD';
  const { i18n } = useTranslation();
  const { colors } = useTheme();
  const income = amountCents > 0;
  const amount = (income ? '+' : '') + formatMoney(amountCents, currency, i18n.language);
  const label = [description, formatDay(postedOn, i18n.language, true), amount, category?.label]
    .filter(Boolean)
    .join(', ');
  const content = (
    <>
      {selected !== undefined ? (
        <View
          style={[
            styles.check,
            { borderColor: colors.muted },
            selected && { backgroundColor: colors.accent, borderColor: colors.accent },
          ]}
        >
          {selected ? <Text style={[styles.tick, { color: colors.onAccent }]}>✓</Text> : null}
        </View>
      ) : null}
      <View style={styles.left}>
        <Text numberOfLines={1} style={[styles.name, { color: colors.text }]}>
          {description}
        </Text>
        <View style={styles.meta}>
          {category ? (
            <View style={[styles.chip, { backgroundColor: colors.chip }]}>
              <View style={[styles.dot, { backgroundColor: category.color ?? colors.muted }]} />
              <Text numberOfLines={1} style={[styles.chipText, { color: colors.chipText }]}>
                {category.label}
              </Text>
            </View>
          ) : null}
          <Text style={[styles.date, { color: colors.muted }]}>
            {formatDay(postedOn, i18n.language)}
          </Text>
          {badge ? (
            <Text style={[styles.badge, { backgroundColor: colors.chip, color: colors.chipText }]}>
              {badge}
            </Text>
          ) : null}
        </View>
      </View>
      <Text style={[styles.amount, { color: income ? colors.accentText : colors.text }]}>
        {amount}
      </Text>
    </>
  );
  const rowStyle = [styles.row, !last && { borderBottomWidth: 1, borderBottomColor: colors.line }];
  if (onPress) {
    const checkbox = selected !== undefined;
    return (
      <Pressable
        onPress={onPress}
        accessibilityRole={checkbox ? 'checkbox' : 'button'}
        accessibilityState={checkbox ? { checked: selected } : undefined}
        accessibilityLabel={label}
        testID={testID}
        style={rowStyle}
      >
        {content}
      </Pressable>
    );
  }
  return (
    <View style={rowStyle} accessible accessibilityLabel={label} testID={testID}>
      {content}
    </View>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingVertical: 12,
    paddingHorizontal: 16,
    gap: 12,
    minHeight: 56,
  },
  left: { flex: 1, minWidth: 0 },
  name: { fontFamily: fonts.bodyMedium, fontSize: size.body },
  meta: { flexDirection: 'row', alignItems: 'center', gap: 6, marginTop: 4, flexWrap: 'wrap' },
  date: { fontFamily: fonts.body, fontSize: size.tiny },
  chip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderRadius: 999,
    maxWidth: 180,
  },
  dot: { width: 7, height: 7, borderRadius: 4 },
  chipText: { fontFamily: fonts.bodySemi, fontSize: 11 },
  badge: {
    fontFamily: fonts.bodySemi,
    fontSize: 11,
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderRadius: 999,
    overflow: 'hidden',
  },
  amount: { fontFamily: fonts.bodySemi, fontSize: size.body },
  check: {
    width: 22,
    height: 22,
    borderRadius: 6,
    borderWidth: 2,
    alignItems: 'center',
    justifyContent: 'center',
  },
  tick: { fontFamily: fonts.bodyBold, fontSize: 13 },
});
