/**
 * All transactions, with their categories (M4, SPEC 7.2).
 *
 * Tap a row to change its category. If other rows from the same merchant
 * would change too, the app asks "Apply to all from this merchant?" and, on
 * yes, saves a rule that also covers future imports. "Select" mode moves
 * many rows at once. A filter shows only Uncategorized rows.
 */

import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { CategoryPicker } from '@/components/CategoryPicker';
import { ChipPicker } from '@/components/ChipPicker';
import { FormError } from '@/components/FormError';
import { Screen } from '@/components/Screen';
import { Sheet } from '@/components/Sheet';
import { TxRow } from '@/components/TxRow';
import { api, type RuleSuggestion, type Transaction } from '@/lib/api';
import { categoryLabel, useCategories } from '@/lib/categories';
import { fonts } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

type Filter = 'all' | 'none';
type Prompt = { suggestion: RuleSuggestion; categoryId: string };

export default function TransactionsScreen() {
  const { t } = useTranslation();
  const { colors } = useTheme();
  const { categories, byId, reload: reloadCategories } = useCategories();
  const [filter, setFilter] = useState<Filter>('all');
  const [rows, setRows] = useState<Transaction[]>([]);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(false);
  const [editing, setEditing] = useState<Transaction | null>(null);
  const [selecting, setSelecting] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [movingMany, setMovingMany] = useState(false);
  const [prompt, setPrompt] = useState<Prompt | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);

  const load = useCallback(
    async (nextPage: number, which: Filter) => {
      try {
        const answer = await api.transactions({
          page: nextPage,
          category: which === 'none' ? 'none' : undefined,
        });
        setRows((old) => (nextPage === 1 ? answer.items : [...old, ...answer.items]));
        setPage(nextPage);
        setHasMore(answer.has_more);
        setError(null);
      } catch (e) {
        setError(e);
      }
    },
    [],
  );

  useFocusEffect(
    useCallback(() => {
      setSelecting(false);
      setSelected(new Set());
      setPrompt(null);
      setNotice(null);
      void reloadCategories();
      void load(1, filter);
    }, [filter, load, reloadCategories]),
  );

  async function pickOne(categoryId: string | null) {
    const tx = editing;
    setEditing(null);
    if (!tx) return;
    try {
      const { transaction, rule_suggestion } = await api.setCategory(tx.id, categoryId);
      setRows((old) => old.map((r) => (r.id === transaction.id ? transaction : r)));
      if (rule_suggestion && categoryId) setPrompt({ suggestion: rule_suggestion, categoryId });
    } catch (e) {
      setError(e);
    }
  }

  async function applyToMerchant() {
    if (!prompt) return;
    try {
      const { recategorized } = await api.createRule(prompt.suggestion.pattern, prompt.categoryId);
      setPrompt(null);
      setNotice(t('transactions.ruleSaved', { count: recategorized }));
      await load(1, filter);
    } catch (e) {
      setError(e);
    }
  }

  async function pickMany(categoryId: string | null) {
    setMovingMany(false);
    try {
      const { updated } = await api.bulkCategorize([...selected], categoryId);
      setNotice(t('transactions.moved', { count: updated }));
      setSelecting(false);
      setSelected(new Set());
      await load(1, filter);
    } catch (e) {
      setError(e);
    }
  }

  function toggle(id: string) {
    setSelected((old) => {
      const next = new Set(old);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  return (
    <Screen title={t('titles.transactions')}>
      <ChipPicker
        label={t('transactions.show')}
        options={[
          { value: 'all', label: t('transactions.all') },
          { value: 'none', label: t('categories.uncategorized') },
        ]}
        value={filter}
        onChange={setFilter}
        testID="filter"
      />
      <View style={styles.actions}>
        {selecting ? (
          <>
            <Button
              label={t('transactions.moveSelected', { count: selected.size })}
              onPress={() => setMovingMany(true)}
              disabled={selected.size === 0}
              testID="move-selected"
            />
            <Button
              label={t('import.cancel')}
              variant="secondary"
              onPress={() => {
                setSelecting(false);
                setSelected(new Set());
              }}
            />
          </>
        ) : (
          <Button
            label={t('transactions.select')}
            variant="secondary"
            onPress={() => setSelecting(true)}
            testID="select-mode"
          />
        )}
      </View>

      {notice ? (
        <Text testID="notice" style={[styles.body, { color: colors.accentText }]}>
          {notice}
        </Text>
      ) : null}
      <FormError error={error} />

      <Card style={styles.listCard}>
        {rows.length === 0 ? (
          <Text style={[styles.empty, { color: colors.muted }]}>{t('transactions.empty')}</Text>
        ) : null}
        {rows.map((tx, i) => {
          const category = tx.category_id ? byId.get(tx.category_id) : undefined;
          return (
            <TxRow
              key={tx.id}
              description={tx.description}
              postedOn={tx.posted_on}
              amountCents={tx.amount_cents}
              currency={tx.currency}
              category={{ label: categoryLabel(category, t), color: category?.color ?? null }}
              onPress={() => (selecting ? toggle(tx.id) : setEditing(tx))}
              selected={selecting ? selected.has(tx.id) : undefined}
              last={i === rows.length - 1}
              testID={`tx-${tx.id}`}
            />
          );
        })}
      </Card>
      {hasMore ? (
        <Button
          label={t('transactions.more')}
          variant="secondary"
          onPress={() => load(page + 1, filter)}
          testID="load-more"
        />
      ) : null}

      <Sheet visible={prompt !== null} onClose={() => setPrompt(null)} testID="apply-sheet">
        <Text style={[styles.promptTitle, { color: colors.text }]}>
          {t('transactions.applyTitle')}
        </Text>
        <Text style={[styles.body, { color: colors.muted }]}>
          {t('transactions.applyBody', {
            count: prompt?.suggestion.matching_count ?? 0,
            merchant: prompt?.suggestion.pattern ?? '',
          })}
        </Text>
        <Button label={t('transactions.applyYes')} onPress={applyToMerchant} testID="apply-yes" />
        <Button
          label={t('transactions.applyNo')}
          variant="secondary"
          onPress={() => setPrompt(null)}
          testID="apply-no"
        />
      </Sheet>
      <CategoryPicker
        visible={editing !== null}
        title={editing?.description ?? ''}
        categories={categories}
        current={editing?.category_id}
        onPick={pickOne}
        onCreated={reloadCategories}
        onClose={() => setEditing(null)}
      />
      <CategoryPicker
        visible={movingMany}
        title={t('transactions.moveSelected', { count: selected.size })}
        categories={categories}
        onPick={pickMany}
        onCreated={reloadCategories}
        onClose={() => setMovingMany(false)}
      />
    </Screen>
  );
}

const styles = StyleSheet.create({
  actions: { gap: 8 },
  promptTitle: { fontFamily: fonts.heading, fontSize: 18 },
  body: { fontFamily: fonts.body, fontSize: 14, lineHeight: 21 },
  empty: { fontFamily: fonts.body, fontSize: 14, padding: 20 },
  listCard: { padding: 0, gap: 0, overflow: 'hidden' },
});
