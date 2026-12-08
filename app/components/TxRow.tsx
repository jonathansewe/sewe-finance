/**
 * One transaction line: description and date on the left, amount right.
 *
 * Money in is shown with a "+" and the accent color; money out in the
 * normal text color (the minus sign is enough). An optional badge marks
 * rows the import preview found already imported.
 */

import { StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { formatCents, formatDay } from '@/lib/money';
import { fonts, size } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

type Props = {
  description: string;
  postedOn: string;
  amountCents: number;
  badge?: string;
  last?: boolean;
};

export function TxRow({ description, postedOn, amountCents, badge, last }: Props) {
  const { i18n } = useTranslation();
  const { colors } = useTheme();
  const income = amountCents > 0;
  const amount = (income ? '+' : '') + formatCents(amountCents, i18n.language);
  return (
    <View
      style={[styles.row, !last && { borderBottomWidth: 1, borderBottomColor: colors.line }]}
      accessible
      accessibilityLabel={`${description}, ${formatDay(postedOn, i18n.language, true)}, ${amount}`}
    >
      <View style={styles.left}>
        <Text numberOfLines={1} style={[styles.name, { color: colors.text }]}>
          {description}
        </Text>
        <View style={styles.meta}>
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
  },
  left: { flex: 1, minWidth: 0 },
  name: { fontFamily: fonts.bodyMedium, fontSize: size.body },
  meta: { flexDirection: 'row', alignItems: 'center', gap: 6, marginTop: 4 },
  date: { fontFamily: fonts.body, fontSize: size.tiny },
  badge: {
    fontFamily: fonts.bodySemi,
    fontSize: 11,
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderRadius: 999,
    overflow: 'hidden',
  },
  amount: { fontFamily: fonts.bodySemi, fontSize: size.body },
});
