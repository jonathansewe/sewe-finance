/**
 * Accounts tab (home): total balance, one tile per account, and the most
 * recent transactions. With accounts in several currencies there is one
 * total per currency, never a sum across them (M12): adding dollars to CFA
 * francs would need an exchange rate, and a made-up rate is a wrong number. Before any import it shows the empty state from the
 * design canvas, whose "Import a statement" button opens the import flow.
 *
 * Data reloads every time the tab comes into focus, so the numbers are
 * fresh right after an import.
 */

import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { FormError } from '@/components/FormError';
import { Screen } from '@/components/Screen';
import { TxRow } from '@/components/TxRow';
import { type Account, api, CURRENCIES, type Transaction } from '@/lib/api';
import { categoryLabel, useCategories } from '@/lib/categories';
import { formatDay, formatMoney } from '@/lib/money';
import { fonts, size } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

const RECENT = 10;

export default function AccountsScreen() {
  const { t, i18n } = useTranslation();
  const { colors } = useTheme();
  const [accounts, setAccounts] = useState<Account[] | null>(null);
  const [recent, setRecent] = useState<Transaction[]>([]);
  const [error, setError] = useState<unknown>(null);
  const { byId, reload: reloadCategories } = useCategories();

  useFocusEffect(
    useCallback(() => {
      let active = true;
      void reloadCategories();
      Promise.all([api.accounts(), api.transactions()])
        .then(([list, page]) => {
          if (!active) return;
          setAccounts(list);
          setRecent(page.items.slice(0, RECENT));
          setError(null);
        })
        .catch((e: unknown) => active && setError(e));
      return () => {
        active = false;
      };
    }, [reloadCategories]),
  );

  const openImport = () => router.push('/import');
  const hasData = (accounts ?? []).some((a) => a.transaction_count > 0);
  // One total per currency held, in a fixed order (USD, EUR, XOF).
  const totals = CURRENCIES.flatMap((currency) => {
    const mine = (accounts ?? []).filter((a) => a.currency === currency);
    return mine.length
      ? [{ currency, minor: mine.reduce((sum, a) => sum + a.current_balance_cents, 0) }]
      : [];
  });

  return (
    <Screen title={t('titles.accounts')}>
      <Card variant="hero">
        <Text style={[styles.small, { color: colors.heroSub }]}>{t('accounts.totalBalance')}</Text>
        {accounts === null && !error ? (
          <ActivityIndicator color={colors.heroText} />
        ) : (
          <View>
            {hasData ? (
              totals.map((tot, i) => (
                <Text
                  key={tot.currency}
                  testID={i === 0 ? 'total-balance' : `total-balance-${tot.currency}`}
                  style={[i === 0 ? styles.big : styles.bigSecond, { color: colors.heroText }]}
                >
                  {formatMoney(tot.minor, tot.currency, i18n.language)}
                </Text>
              ))
            ) : (
              <Text testID="total-balance" style={[styles.big, { color: colors.heroText }]}>
                —
              </Text>
            )}
          </View>
        )}
        {hasData ? (
          <View style={styles.tiles}>
            {(accounts ?? []).map((a) => (
              <View key={a.id} style={[styles.tile, { backgroundColor: colors.heroTile }]}>
                <Text numberOfLines={1} style={[styles.tileName, { color: colors.heroSub }]}>
                  {a.nickname}
                  {a.last4 ? ` ··${a.last4}` : ''}
                </Text>
                <Text style={[styles.tileAmount, { color: colors.heroText }]}>
                  {formatMoney(a.current_balance_cents, a.currency, i18n.language)}
                </Text>
                <Text numberOfLines={1} style={[styles.tileNote, { color: colors.heroSub }]}>
                  {a.balance_source === 'statement' && a.balance_as_of
                    ? t('accounts.asOf', { date: formatDay(a.balance_as_of, i18n.language) })
                    : t('accounts.fromTransactions')}
                </Text>
              </View>
            ))}
          </View>
        ) : null}
      </Card>

      <FormError error={error} />

      {accounts !== null && !hasData ? (
        <Card>
          <Text style={[styles.cardTitle, { color: colors.text }]}>{t('accounts.emptyTitle')}</Text>
          <Text style={[styles.body, { color: colors.muted }]}>{t('accounts.emptyBody')}</Text>
          <Button label={t('accounts.importStatement')} onPress={openImport} testID="import-start" />
          <Pressable
            disabled
            accessibilityRole="button"
            accessibilityState={{ disabled: true }}
            style={[styles.secondary, { borderColor: colors.line }]}
          >
            <Text style={[styles.buttonText, { color: colors.muted }]}>
              {t('accounts.connectBank')}
            </Text>
          </Pressable>
        </Card>
      ) : null}

      {hasData ? (
        <>
          <View style={styles.sectionHead}>
            <Text style={[styles.section, { color: colors.text }]}>{t('accounts.recent')}</Text>
            <Pressable
              onPress={() => router.push('/transactions')}
              accessibilityRole="link"
              testID="see-all"
              style={[styles.pill, { borderColor: colors.line, backgroundColor: colors.surface }]}
            >
              <Text style={[styles.pillText, { color: colors.text }]}>{t('accounts.seeAll')}</Text>
            </Pressable>
            <Pressable
              onPress={openImport}
              accessibilityRole="button"
              testID="import-more"
              style={[styles.pill, { borderColor: colors.line, backgroundColor: colors.surface }]}
            >
              <Text style={[styles.pillText, { color: colors.text }]}>
                {t('accounts.importShort')}
              </Text>
            </Pressable>
          </View>
          <Card style={styles.listCard}>
            {recent.map((tx, i) => (
              <TxRow
                key={tx.id}
                description={tx.description}
                postedOn={tx.posted_on}
                amountCents={tx.amount_cents}
                currency={tx.currency}
                category={{
                  label: categoryLabel(tx.category_id ? byId.get(tx.category_id) : undefined, t),
                  color: (tx.category_id && byId.get(tx.category_id)?.color) || null,
                }}
                last={i === recent.length - 1}
              />
            ))}
          </Card>
        </>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  small: { fontFamily: fonts.body, fontSize: size.small },
  big: { fontFamily: fonts.heading, fontSize: size.bigNumber, letterSpacing: -0.5 },
  bigSecond: { fontFamily: fonts.heading, fontSize: 22, letterSpacing: -0.3 },
  tiles: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  tile: { borderRadius: 12, paddingVertical: 8, paddingHorizontal: 10, minWidth: '31%', flexGrow: 1 },
  tileName: { fontFamily: fonts.body, fontSize: 11 },
  tileAmount: { fontFamily: fonts.bodyBold, fontSize: 14 },
  tileNote: { fontFamily: fonts.body, fontSize: 10 },
  cardTitle: { fontFamily: fonts.heading, fontSize: 20 },
  body: { fontFamily: fonts.body, fontSize: 14, lineHeight: 21 },
  secondary: {
    height: 50,
    borderRadius: 999,
    borderWidth: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  buttonText: { fontFamily: fonts.bodyBold, fontSize: size.body },
  sectionHead: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginTop: 4,
    gap: 8,
  },
  section: { fontFamily: fonts.headingSemi, fontSize: size.section, flex: 1 },
  pill: {
    minHeight: 36,
    paddingHorizontal: 12,
    borderRadius: 999,
    borderWidth: 1,
    justifyContent: 'center',
  },
  pillText: { fontFamily: fonts.bodySemi, fontSize: size.small },
  listCard: { padding: 0, gap: 0, overflow: 'hidden' },
});
