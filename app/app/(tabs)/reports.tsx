/**
 * Reports (SPEC 7.3, design canvas "Reports"): pick Day / Week / Month /
 * Year, step back and forward, and see what you spent, by category, over
 * the last 6 periods, at which merchants, plus detected subscriptions.
 *
 * Every number comes from the API's services/reports.py, the same code the
 * AI chat will use (M7), so the two can never disagree. Exports download a
 * CSV or PDF of exactly the period on screen (web).
 *
 * Each report is in one currency (M12). With accounts in more than one, a
 * switcher picks which; amounts are never converted or added across them.
 */

import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { BarChart } from '@/components/BarChart';
import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { FormError } from '@/components/FormError';
import { Screen } from '@/components/Screen';
import { Segmented } from '@/components/Segmented';
import {
  api,
  ApiError,
  type ByCategory,
  type Currency,
  type MerchantTotal,
  type ReportPeriod,
  type Subscription,
  type Summary,
  type TrendPoint,
} from '@/lib/api';
import { categoryLabel, useCategories } from '@/lib/categories';
import { fromIso, periodLabel, shift, todayIso } from '@/lib/dates';
import { formatDay, formatMoney } from '@/lib/money';
import { fonts, size } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

const PERIODS: ReportPeriod[] = ['day', 'week', 'month', 'year'];
const MAX_BARS = 6;

type Data = {
  summary: Summary;
  byCategory: ByCategory;
  trend: TrendPoint[];
  merchants: MerchantTotal[];
  subscriptions: Subscription[];
};

export default function ReportsScreen() {
  const { t, i18n } = useTranslation();
  const { colors } = useTheme();
  const { byId, reload: reloadCategories } = useCategories();
  const [period, setPeriod] = useState<ReportPeriod>('month');
  const [on, setOn] = useState(todayIso());
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [exporting, setExporting] = useState<'csv' | 'pdf' | null>(null);
  const [currencies, setCurrencies] = useState<Currency[]>([]);
  const [currency, setCurrency] = useState<Currency>('USD');
  // Format with the currency the API says the numbers are in, not the
  // switcher's: while a new currency loads, the old figures keep their sign.
  const shownCurrency = data?.summary.currency ?? currency;
  const money = (minor: number) => formatMoney(minor, shownCurrency, i18n.language);

  useFocusEffect(
    useCallback(() => {
      let active = true;
      api
        .reportCurrencies()
        .then(({ items }) => {
          if (!active) return;
          setCurrencies(items);
          // Someone with only franc accounts should land on francs.
          setCurrency((current) => (items.length && !items.includes(current) ? items[0] : current));
        })
        .catch(() => undefined); // the reports below show any real error
      return () => {
        active = false;
      };
    }, []),
  );

  useFocusEffect(
    useCallback(() => {
      let active = true;
      const params = { period, on, currency };
      void reloadCategories();
      Promise.all([
        api.reportSummary(params),
        api.reportByCategory(params),
        api.reportTrend(params),
        api.reportTopMerchants(params),
        api.subscriptions(currency),
      ])
        .then(([summary, byCategory, trend, merchants, subscriptions]) => {
          if (!active) return;
          setData({ summary, byCategory, trend: trend.items, merchants: merchants.items, subscriptions });
          setError(null);
        })
        .catch((e: unknown) => active && setError(e));
      return () => {
        active = false;
      };
    }, [period, on, currency, reloadCategories]),
  );

  async function exportAs(format: 'csv' | 'pdf') {
    if (Platform.OS !== 'web') {
      setError(new ApiError(0, 'export_web_only', ''));
      return;
    }
    setExporting(format);
    try {
      const blob = await api.exportReport(format, { period, on, currency });
      // Hand the file to the browser as a download, then free the memory.
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      const suffix = currency === 'USD' ? '' : `-${currency}`;
      link.download = `sewe-${data?.summary.start ?? on}-${data?.summary.end ?? on}${suffix}.${format}`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setError(e);
    } finally {
      setExporting(null);
    }
  }

  const label = data ? periodLabel(period, data.summary.start, data.summary.end, i18n.language) : '';
  const items = data?.byCategory.items ?? [];
  const shown = items.slice(0, MAX_BARS);
  const rest = items.slice(MAX_BARS).reduce((sum, i) => sum + i.spent_cents, 0);
  const bars = shown.map((i) => {
    const category = i.category_id ? byId.get(i.category_id) : undefined;
    return {
      key: i.category_id ?? 'none',
      label: categoryLabel(category, t),
      value: i.spent_cents,
      display: money(i.spent_cents),
      color: category?.color,
    };
  });
  if (rest > 0) bars.push({ key: 'other', label: t('reports.other'), value: rest, display: money(rest), color: undefined });
  const trendBars = (data?.trend ?? []).map((p) => ({
    key: p.start,
    label: periodLabel(period, p.start, p.end, i18n.language).split(' ')[0],
    value: p.spent_cents,
    display: money(p.spent_cents),
    color: undefined,
  }));
  const muted = { color: colors.muted };
  const text = { color: colors.text };

  return (
    <Screen title={t('titles.reports')}>
      <Segmented
        testID="period"
        value={period}
        onChange={(p) => {
          setPeriod(p);
          setOn(todayIso());
        }}
        options={PERIODS.map((p) => ({ value: p, label: t(`reports.${p}`) }))}
      />
      {currencies.length > 1 ? (
        <Segmented
          testID="report-currency"
          accessibilityLabel={t('currency.reportsSwitch')}
          value={currency}
          onChange={setCurrency}
          options={currencies.map((c) => ({ value: c, label: t(`currency.short.${c}`) }))}
        />
      ) : null}
      <View style={styles.stepper}>
        <Pressable
          onPress={() => setOn(shift(on, period, -1))}
          accessibilityRole="button"
          accessibilityLabel={t('reports.previous')}
          testID="previous"
          style={[styles.arrow, { borderColor: colors.line }]}
        >
          <Text style={[styles.arrowText, text]}>‹</Text>
        </Pressable>
        <Text testID="period-label" style={[styles.periodLabel, text]}>
          {label}
        </Text>
        <Pressable
          onPress={() => setOn(shift(on, period, 1))}
          accessibilityRole="button"
          accessibilityLabel={t('reports.next')}
          disabled={fromIso(shift(on, period, 1)) > new Date()}
          testID="next"
          style={[styles.arrow, { borderColor: colors.line }]}
        >
          <Text style={[styles.arrowText, text]}>›</Text>
        </Pressable>
      </View>

      <FormError error={error} />

      {data ? (
        <>
          <Card>
            <Text style={[styles.small, muted]}>{t('reports.spentIn', { period: label })}</Text>
            <Text testID="spent-total" style={[styles.big, text]}>
              {money(data.summary.spent_cents)}
            </Text>
            <Text testID="income-net" style={[styles.small, muted]}>
              {t('reports.incomeNet', {
                income: money(data.summary.income_cents),
                net: money(data.summary.net_cents),
              })}
            </Text>
            {bars.length ? (
              <BarChart
                testID="by-category"
                bars={bars}
                summary={bars.map((b) => `${b.label} ${b.display}`).join(', ')}
              />
            ) : (
              <Text style={[styles.body, muted]}>{t('reports.empty')}</Text>
            )}
          </Card>

          <Card>
            <Text style={[styles.section, text]}>{t('reports.trend')}</Text>
            <BarChart
              testID="trend"
              bars={trendBars}
              summary={trendBars.map((b) => `${b.label} ${b.display}`).join(', ')}
            />
          </Card>

          {data.merchants.length ? (
            <Card>
              <Text style={[styles.section, text]}>{t('reports.topMerchants')}</Text>
              {data.merchants.map((m) => (
                <View key={m.merchant} style={[styles.line, { borderBottomColor: colors.line }]}>
                  <Text numberOfLines={1} style={[styles.body, text, styles.flex]}>
                    {m.merchant}
                  </Text>
                  <Text style={[styles.amount, text]}>{money(m.spent_cents)}</Text>
                </View>
              ))}
            </Card>
          ) : null}

          <Card>
            <Text style={[styles.section, text]}>{t('reports.subscriptions')}</Text>
            {data.subscriptions.length === 0 ? (
              <Text style={[styles.body, muted]}>{t('reports.noSubscriptions')}</Text>
            ) : null}
            {data.subscriptions.map((s) => (
              <View key={s.merchant} style={[styles.line, { borderBottomColor: colors.line }]}>
                <View style={styles.flex}>
                  <Text numberOfLines={1} style={[styles.body, text]}>
                    {s.description}
                  </Text>
                  <Text style={[styles.small, muted]}>
                    {t('reports.cadence', {
                      days: s.cadence_days,
                      date: formatDay(s.next_expected_on, i18n.language),
                    })}
                  </Text>
                </View>
                <Text style={[styles.amount, text]}>{money(s.typical_amount_cents)}</Text>
              </View>
            ))}
          </Card>

          <View style={styles.exports}>
            <Button
              label={t('reports.exportCsv')}
              variant="secondary"
              busy={exporting === 'csv'}
              onPress={() => exportAs('csv')}
              testID="export-csv"
            />
            <Button
              label={t('reports.exportPdf')}
              variant="secondary"
              busy={exporting === 'pdf'}
              onPress={() => exportAs('pdf')}
              testID="export-pdf"
            />
          </View>
        </>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  stepper: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  arrow: {
    width: 44,
    height: 44,
    borderRadius: 22,
    borderWidth: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  arrowText: { fontFamily: fonts.bodyBold, fontSize: 22, marginTop: -2 },
  periodLabel: { flex: 1, textAlign: 'center', fontFamily: fonts.headingSemi, fontSize: size.section },
  small: { fontFamily: fonts.body, fontSize: size.small },
  big: { fontFamily: fonts.heading, fontSize: size.bigNumber, letterSpacing: -1 },
  section: { fontFamily: fonts.headingSemi, fontSize: size.section },
  body: { fontFamily: fonts.body, fontSize: 14 },
  amount: { fontFamily: fonts.bodyBold, fontSize: 14 },
  line: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    paddingVertical: 10,
    borderBottomWidth: 1,
  },
  flex: { flex: 1, minWidth: 0 },
  exports: { gap: 8 },
});
