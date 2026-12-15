/**
 * Receipt tab (SPEC 7.4): photo → AI reads it → you check every field → save.
 *
 * Three steps on one screen: pick a photo; review the fields the AI filled
 * in (anything it couldn't read is empty); then choose what the receipt is:
 *   - cash: creates a cash expense (the receipt is the only record);
 *   - a card charge already in your accounts (offered when amount and date
 *     fit): links the receipt to it, no second transaction;
 *   - keep only: stores the receipt without a transaction.
 * The photo is sent only when you tap Take photo / From Photos (SPEC 6.4).
 */

import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { Image, StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { CategoryPicker } from '@/components/CategoryPicker';
import { ChipPicker } from '@/components/ChipPicker';
import { FormError } from '@/components/FormError';
import { Screen } from '@/components/Screen';
import { TextField } from '@/components/TextField';
import { TxRow } from '@/components/TxRow';
import {
  api,
  ApiError,
  type PaymentMethod,
  type Receipt,
  type ReceiptConfirm,
  type Transaction,
} from '@/lib/api';
import { categoryLabel, useCategories } from '@/lib/categories';
import { formatCents, parseDollars, parseIsoDate } from '@/lib/money';
import { PhotoPermissionError, PhotoTooLargeError, pickPhoto } from '@/lib/photos';
import { fonts, radius, size } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

type Done = { mode: ReceiptConfirm['mode']; merchant: string; totalCents: number | null };

const METHODS: PaymentMethod[] = ['cash', 'card', 'other'];

function cents(value: number | null): string {
  return value === null ? '' : (value / 100).toFixed(2);
}

export default function ReceiptScreen() {
  const { t, i18n } = useTranslation();
  const { colors } = useTheme();
  const [receipt, setReceipt] = useState<Receipt | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [merchant, setMerchant] = useState('');
  const [total, setTotal] = useState('');
  const [date, setDate] = useState('');
  const [method, setMethod] = useState<PaymentMethod | null>(null);
  const [categoryId, setCategoryId] = useState<string | null>(null);
  const [picking, setPicking] = useState(false);
  const [done, setDone] = useState<Done | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const { categories, byId, reload: reloadCategories } = useCategories();

  const reset = useCallback(() => {
    setReceipt(null);
    setPreview(null);
    setDone(null);
    setError(null);
    setCategoryId(null);
  }, []);

  // Tab screens stay mounted: start a fresh scan on every visit.
  useFocusEffect(
    useCallback(() => {
      reset();
      void reloadCategories();
    }, [reset, reloadCategories]),
  );

  function load(r: Receipt) {
    setReceipt(r);
    setMerchant(r.merchant ?? '');
    setTotal(cents(r.total_cents));
    setDate(r.purchased_on ?? '');
    setMethod(r.payment_method);
  }

  async function take(source: 'camera' | 'library') {
    setError(null);
    setBusy(true);
    try {
      const photo = await pickPhoto(source);
      if (!photo) return;
      setPreview(photo.previewUri);
      load(await api.scanReceipt(photo.file));
    } catch (e) {
      if (e instanceof PhotoTooLargeError) setError(new ApiError(413, 'file_too_large', ''));
      else if (e instanceof PhotoPermissionError) setError(new ApiError(0, 'camera_denied', ''));
      else setError(e);
    } finally {
      setBusy(false);
    }
  }

  /** The form's values, or an error code if one is unusable. */
  function readForm() {
    const totalCents = parseDollars(total);
    const purchasedOn = parseIsoDate(date);
    return { merchant: merchant.trim(), totalCents, purchasedOn };
  }

  /** Save the fields; the answer carries fresh card-charge candidates. */
  async function save(): Promise<Receipt | null> {
    if (!receipt) return null;
    const form = readForm();
    const patch: Parameters<typeof api.patchReceipt>[1] = { payment_method: method };
    if (form.merchant) patch.merchant = form.merchant;
    if (form.totalCents !== null) patch.total_cents = form.totalCents;
    if (form.purchasedOn) patch.purchased_on = form.purchasedOn;
    const updated = await api.patchReceipt(receipt.id, patch);
    setReceipt(updated);
    return updated;
  }

  async function update() {
    setBusy(true);
    setError(null);
    try {
      await save();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  async function finish(mode: ReceiptConfirm['mode'], transaction?: Transaction) {
    if (!receipt) return;
    setError(null);
    const form = readForm();
    if (mode === 'cash' && (!form.merchant || form.totalCents === null || !form.purchasedOn)) {
      setError(new ApiError(422, 'receipt_incomplete', ''));
      return;
    }
    setBusy(true);
    try {
      const saved = await save();
      const body: ReceiptConfirm = { mode };
      if (mode === 'match') body.transaction_id = transaction?.id;
      if (mode === 'cash') body.category_id = categoryId;
      await api.confirmReceipt((saved ?? receipt).id, body);
      setDone({ mode, merchant: form.merchant, totalCents: form.totalCents });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  const text = { color: colors.text };
  const muted = { color: colors.muted };

  if (done) {
    const money = done.totalCents === null ? '' : formatCents(done.totalCents, i18n.language);
    return (
      <Screen title={t('titles.receipt')}>
        <Card>
          <Text style={[styles.cardTitle, text]}>{t('receipt.doneTitle')}</Text>
          <Text testID="receipt-report" style={[styles.body, muted]}>
            {t(`receipt.done_${done.mode}`, { merchant: done.merchant, total: money })}
          </Text>
          <Button label={t('receipt.another')} onPress={reset} testID="scan-another" />
        </Card>
      </Screen>
    );
  }

  return (
    <Screen title={t('titles.receipt')}>
      <Card>
        <View
          style={[styles.frame, { borderColor: colors.frameLine, backgroundColor: colors.field }]}
        >
          {preview ? (
            <Image
              source={{ uri: preview }}
              style={styles.photo}
              resizeMode="contain"
              accessibilityLabel={t('receipt.photoAlt')}
            />
          ) : (
            <Text style={[styles.body, muted, styles.center]}>{t('receipt.frameHint')}</Text>
          )}
        </View>
        <Button
          label={t('receipt.takePhoto')}
          onPress={() => take('camera')}
          busy={busy && !receipt}
          testID="take-photo"
        />
        <Button
          label={t('receipt.fromPhotos')}
          variant="secondary"
          onPress={() => take('library')}
          disabled={busy}
          testID="from-photos"
        />
        <Text style={[styles.small, muted]}>{t('receipt.privacy')}</Text>
        {!receipt ? <FormError error={error} /> : null}
      </Card>

      {receipt ? (
        <Card>
          <Text style={[styles.cardTitle, text]}>{t('receipt.reviewTitle')}</Text>
          <Text style={[styles.body, muted]} testID="receipt-note">
            {receipt.read_by_ai ? t('receipt.checkFields') : t('receipt.unreadable')}
          </Text>
          <TextField
            label={t('receipt.merchant')}
            value={merchant}
            onChangeText={setMerchant}
            autoCapitalize="words"
            maxLength={120}
            testID="receipt-merchant"
          />
          <TextField
            label={t('receipt.total')}
            value={total}
            onChangeText={setTotal}
            keyboardType="decimal-pad"
            placeholder="0.00"
            testID="receipt-total"
          />
          <TextField
            label={t('receipt.date')}
            value={date}
            onChangeText={setDate}
            placeholder="2026-10-31"
            maxLength={10}
            testID="receipt-date"
          />
          <ChipPicker
            label={t('receipt.method')}
            options={METHODS.map((value) => ({ value, label: t(`receipt.method_${value}`) }))}
            value={method}
            onChange={setMethod}
            testID="receipt-method"
          />
          <Button
            label={t('receipt.update')}
            variant="secondary"
            onPress={update}
            busy={busy}
            testID="receipt-update"
          />
        </Card>
      ) : null}

      {receipt && receipt.candidates.length > 0 ? (
        <Card style={styles.listCard}>
          <View style={styles.pad}>
            <Text style={[styles.cardTitle, text]}>{t('receipt.matchTitle')}</Text>
            <Text style={[styles.body, muted]}>{t('receipt.matchBody')}</Text>
          </View>
          {receipt.candidates.map((tx, i) => (
            <View key={tx.id} style={[styles.matchRow, { borderColor: colors.line }]}>
              <TxRow
                description={tx.description}
                postedOn={tx.posted_on}
                amountCents={tx.amount_cents}
                currency={tx.currency}
                badge={i === 0 ? t('receipt.bestMatch') : undefined}
                category={{
                  label: categoryLabel(tx.category_id ? byId.get(tx.category_id) : undefined, t),
                  color: (tx.category_id && byId.get(tx.category_id)?.color) || null,
                }}
                last
              />
              <View style={styles.pad}>
                <Button
                  label={t('receipt.useThis')}
                  onPress={() => finish('match', tx)}
                  busy={busy}
                  testID={`match-${i}`}
                />
              </View>
            </View>
          ))}
        </Card>
      ) : null}

      {receipt ? (
        <Card>
          <Text style={[styles.cardTitle, text]}>{t('receipt.saveTitle')}</Text>
          <Button
            label={t('receipt.categoryButton', {
              name: categoryId ? categoryLabel(byId.get(categoryId), t) : t('receipt.automatic'),
            })}
            variant="secondary"
            onPress={() => setPicking(true)}
            testID="receipt-category"
          />
          <Button
            label={t('receipt.addCash')}
            onPress={() => finish('cash')}
            busy={busy}
            testID="add-cash"
          />
          <Button
            label={t('receipt.keepOnly')}
            variant="secondary"
            onPress={() => finish('keep')}
            disabled={busy}
            testID="keep-only"
          />
          <FormError error={error} />
        </Card>
      ) : null}

      <CategoryPicker
        visible={picking}
        title={t('receipt.categoryTitle')}
        categories={categories}
        current={categoryId}
        onPick={(id) => {
          setCategoryId(id);
          setPicking(false);
        }}
        onCreated={() => void reloadCategories()}
        onClose={() => setPicking(false)}
      />
    </Screen>
  );
}

const styles = StyleSheet.create({
  cardTitle: { fontFamily: fonts.heading, fontSize: 20 },
  body: { fontFamily: fonts.body, fontSize: 14, lineHeight: 21 },
  small: { fontFamily: fonts.body, fontSize: size.tiny },
  center: { textAlign: 'center' },
  frame: {
    height: 220,
    borderWidth: 2,
    borderStyle: 'dashed',
    borderRadius: radius.card,
    alignItems: 'center',
    justifyContent: 'center',
    padding: 16,
    overflow: 'hidden',
  },
  photo: { width: '100%', height: '100%' },
  listCard: { paddingHorizontal: 0 },
  pad: { paddingHorizontal: 20, gap: 8 },
  matchRow: { borderTopWidth: 1, paddingBottom: 12, gap: 8 },
});
