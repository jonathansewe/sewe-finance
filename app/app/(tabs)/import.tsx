/**
 * Import a statement (SPEC 7.1): pick an account, pick a file, check the
 * preview, confirm, then see "X imported, Y skipped as duplicates".
 *
 * Nothing is saved until Confirm: the preview only parks parsed rows on
 * the server. A new CSV layout that the API can't read with certainty
 * comes back as `mapping_required`; the user picks the columns once and
 * the API remembers them for that bank's layout (D-58).
 */

import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { ChipPicker } from '@/components/ChipPicker';
import { FormError } from '@/components/FormError';
import { Screen } from '@/components/Screen';
import { TextField } from '@/components/TextField';
import { TxRow } from '@/components/TxRow';
import {
  type Account,
  type AccountType,
  api,
  ApiError,
  CURRENCIES,
  type CsvMapping,
  type Currency,
  type ImportResult,
  type MappingRequired,
  type PreviewReady,
  type UploadFile,
} from '@/lib/api';
import { categoryLabel, useCategories } from '@/lib/categories';
import { FileTooLargeError, pickStatement } from '@/lib/files';
import { formatDay } from '@/lib/money';
import { fonts, size } from '@/theme/tokens';
import { useTheme } from '@/theme/ThemeProvider';

const NEW = 'new';
const TYPES: AccountType[] = ['checking', 'savings', 'credit', 'cash'];

/** "%m/%d/%Y" → "10/31/2026": show formats as an example date. */
function exampleDate(format: string): string {
  return format.replace('%Y', '2026').replace('%y', '26').replace('%m', '10').replace('%d', '31');
}

export default function ImportScreen() {
  const { t, i18n } = useTranslation();
  const { colors } = useTheme();
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [accountId, setAccountId] = useState<string>(NEW);
  const [newName, setNewName] = useState('');
  const [newType, setNewType] = useState<AccountType>('checking');
  // The account's currency decides how the file's amounts are read: "1.500"
  // is 1,500 francs on an XOF account but $1.50 on a USD one (M12).
  const [newCurrency, setNewCurrency] = useState<Currency>('USD');
  const [file, setFile] = useState<UploadFile | null>(null);
  const [mappingInfo, setMappingInfo] = useState<MappingRequired | null>(null);
  const [mapping, setMapping] = useState<CsvMapping | null>(null);
  const [preview, setPreview] = useState<PreviewReady | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const { byId, reload: reloadCategories } = useCategories();

  const resetPreview = useCallback(() => {
    setPreview(null);
    setMappingInfo(null);
    setMapping(null);
    setError(null);
  }, []);

  // Tab screens stay mounted, so start fresh on every visit: otherwise the
  // second import would open on the first one's report.
  useFocusEffect(
    useCallback(() => {
      let active = true;
      resetPreview();
      void reloadCategories();
      setResult(null);
      setFile(null);
      setNewName('');
      api
        .accounts()
        .then((list) => {
          if (!active) return;
          setAccounts(list);
          setAccountId(list.length ? list[0].id : NEW);
        })
        .catch((e: unknown) => active && setError(e));
      return () => {
        active = false;
      };
    }, [resetPreview, reloadCategories]),
  );

  async function choose() {
    setError(null);
    try {
      const picked = await pickStatement();
      if (picked) {
        setFile(picked);
        resetPreview();
      }
    } catch (e) {
      setError(e instanceof FileTooLargeError ? new ApiError(413, 'file_too_large', '') : e);
    }
  }

  async function runPreview(withMapping?: CsvMapping) {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      let target = accountId;
      if (target === NEW) {
        const created = await api.createAccount(newName.trim(), newType, newCurrency);
        setAccounts((list) => [...list, created]);
        setAccountId(created.id);
        target = created.id;
      }
      const answer = await api.previewImport(file, target, withMapping);
      if (answer.status === 'mapping_required') {
        setMappingInfo(answer);
        setMapping(
          answer.suggested ?? {
            date_column: 0,
            description_column: Math.min(1, answer.columns.length - 1),
            date_format: answer.date_formats[0],
            amount_column: Math.min(2, answer.columns.length - 1),
            debit_column: null,
            credit_column: null,
            balance_column: null,
            negate: false,
          },
        );
        setPreview(null);
      } else {
        setMappingInfo(null);
        setPreview(answer);
      }
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    if (!preview) return;
    setBusy(true);
    setError(null);
    try {
      setResult(await api.confirmImport(preview.import_id));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  const text = { color: colors.text };
  const muted = { color: colors.muted };

  if (result) {
    return (
      <Screen title={t('titles.import')}>
        <Card>
          <Text style={[styles.cardTitle, text]}>{t('import.doneTitle')}</Text>
          <Text testID="import-report" style={[styles.body, muted]}>
            {t('import.doneBody', {
              imported: result.imported,
              skipped: result.skipped_duplicates,
            })}
          </Text>
          <Button label={t('import.backToAccounts')} onPress={() => router.replace('/')} />
        </Card>
      </Screen>
    );
  }

  const accountOptions = [
    ...accounts.map((a) => ({
      value: a.id,
      label:
        a.currency === 'USD' ? a.nickname : `${a.nickname} · ${t(`currency.short.${a.currency}`)}`,
    })),
    { value: NEW, label: t('import.newAccount') },
  ];
  const previewCurrency = accounts.find((a) => a.id === accountId)?.currency ?? newCurrency;
  const canPreview = !!file && (accountId !== NEW || newName.trim().length > 0);
  const columnOptions = (mappingInfo?.columns ?? []).map((name, i) => ({
    value: i,
    label: name || `#${i + 1}`,
  }));
  const twoColumns = mapping?.amount_column === null;

  return (
    <Screen title={t('titles.import')}>
      <Text style={[styles.body, muted]}>{t('import.intro')}</Text>

      <Card>
        <ChipPicker
          label={t('import.account')}
          options={accountOptions}
          value={accountId}
          onChange={(value) => {
            setAccountId(value);
            resetPreview();
          }}
          testID="account-picker"
        />
        {accountId === NEW ? (
          <>
            <TextField
              label={t('import.nickname')}
              value={newName}
              onChangeText={setNewName}
              autoCapitalize="words"
              maxLength={60}
              testID="account-name"
            />
            <ChipPicker
              label={t('import.type')}
              options={TYPES.map((value) => ({ value, label: t(`import.${value}`) }))}
              value={newType}
              onChange={setNewType}
              testID="account-type"
            />
            <ChipPicker
              label={t('currency.label')}
              options={CURRENCIES.map((value) => ({ value, label: t(`currency.name.${value}`) }))}
              value={newCurrency}
              onChange={setNewCurrency}
              testID="account-currency"
            />
          </>
        ) : null}
        <Button
          label={t('import.chooseFile')}
          variant="secondary"
          onPress={choose}
          testID="choose-file"
        />
        {file ? <Text style={[styles.body, text]}>{t('import.chosen', { name: file.name })}</Text> : null}
        {!preview && !mappingInfo ? (
          <Button
            label={t('import.preview')}
            onPress={() => runPreview()}
            busy={busy}
            disabled={!canPreview}
            testID="preview"
          />
        ) : null}
        <FormError error={error} />
      </Card>

      {mappingInfo && mapping ? (
        <Card>
          <Text style={[styles.cardTitle, text]}>{t('import.mappingTitle')}</Text>
          <Text style={[styles.body, muted]}>{t('import.mappingBody')}</Text>
          {mappingInfo.sample[0] ? (
            <Text style={[styles.small, muted]} numberOfLines={2}>
              {t('import.firstRow', { row: mappingInfo.sample[0].join(' · ') })}
            </Text>
          ) : null}
          <ChipPicker
            label={t('import.fieldDate')}
            options={columnOptions}
            value={mapping.date_column}
            onChange={(v) => setMapping({ ...mapping, date_column: v })}
            testID="map-date"
          />
          <ChipPicker
            label={t('import.fieldDateFormat')}
            options={mappingInfo.date_formats.map((f) => ({ value: f, label: exampleDate(f) }))}
            value={mapping.date_format}
            onChange={(v) => setMapping({ ...mapping, date_format: v })}
            testID="map-format"
          />
          <ChipPicker
            label={t('import.fieldDescription')}
            options={columnOptions}
            value={mapping.description_column}
            onChange={(v) => setMapping({ ...mapping, description_column: v })}
            testID="map-description"
          />
          <ChipPicker
            label={t('import.amountMode')}
            options={[
              { value: 'one', label: t('import.oneColumn') },
              { value: 'two', label: t('import.twoColumns') },
            ]}
            value={twoColumns ? 'two' : 'one'}
            onChange={(v) =>
              setMapping(
                v === 'one'
                  ? { ...mapping, amount_column: mapping.debit_column ?? 0, debit_column: null, credit_column: null }
                  : { ...mapping, amount_column: null, debit_column: mapping.amount_column ?? 0, credit_column: null },
              )
            }
            testID="map-mode"
          />
          {twoColumns ? (
            <>
              <ChipPicker
                label={t('import.fieldDebit')}
                options={columnOptions}
                value={mapping.debit_column}
                onChange={(v) => setMapping({ ...mapping, debit_column: v })}
                testID="map-debit"
              />
              <ChipPicker
                label={t('import.fieldCredit')}
                options={columnOptions}
                value={mapping.credit_column}
                onChange={(v) => setMapping({ ...mapping, credit_column: v })}
                testID="map-credit"
              />
            </>
          ) : (
            <ChipPicker
              label={t('import.fieldAmount')}
              options={columnOptions}
              value={mapping.amount_column}
              onChange={(v) => setMapping({ ...mapping, amount_column: v })}
              testID="map-amount"
            />
          )}
          <ChipPicker
            label={t('import.signs')}
            options={[
              { value: 'as-is', label: t('import.signsAsIs') },
              { value: 'flip', label: t('import.signsFlip') },
            ]}
            value={mapping.negate ? 'flip' : 'as-is'}
            onChange={(v) => setMapping({ ...mapping, negate: v === 'flip' })}
            testID="map-signs"
          />
          <Button
            label={t('import.preview')}
            onPress={() => runPreview(mapping)}
            busy={busy}
            testID="preview-mapped"
          />
        </Card>
      ) : null}

      {preview ? (
        <Card style={styles.previewCard}>
          <View style={styles.previewHead}>
            <Text style={[styles.cardTitle, text]}>{t('import.preview')}</Text>
            <Text style={[styles.body, text]}>{t('import.found', { count: preview.row_count })}</Text>
            <Text testID="preview-counts" style={[styles.body, muted]}>
              {t('import.newVsDup', { new: preview.new_count, dup: preview.duplicate_count })}
            </Text>
            {preview.already_imported_on ? (
              <Text style={[styles.body, { color: colors.danger }]}>
                {t('import.alreadyImported', {
                  date: formatDay(preview.already_imported_on.slice(0, 10), i18n.language, true),
                })}
              </Text>
            ) : null}
          </View>
          <View style={[styles.list, { borderColor: colors.line }]}>
            {preview.rows.map((row, i) => (
              <TxRow
                key={`${row.posted_on}-${i}`}
                description={row.description}
                postedOn={row.posted_on}
                amountCents={row.amount_cents}
                currency={previewCurrency}
                badge={row.is_duplicate ? t('import.duplicate') : undefined}
                category={{
                  label: categoryLabel(row.category_id ? byId.get(row.category_id) : undefined, t),
                  color: (row.category_id && byId.get(row.category_id)?.color) || null,
                }}
                last={i === preview.rows.length - 1}
              />
            ))}
          </View>
          {preview.row_count > preview.rows.length ? (
            <Text style={[styles.small, muted]}>
              {t('import.showingFirst', { count: preview.rows.length })}
            </Text>
          ) : null}
          <View style={styles.previewHead}>
            <Button
              label={
                preview.new_count > 0
                  ? t('import.confirm', { count: preview.new_count })
                  : t('import.confirmNone')
              }
              onPress={confirm}
              busy={busy}
              testID="confirm"
            />
            <Button
              label={t('import.cancel')}
              variant="secondary"
              onPress={() => router.replace('/')}
            />
          </View>
        </Card>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  cardTitle: { fontFamily: fonts.heading, fontSize: 20 },
  body: { fontFamily: fonts.body, fontSize: 14, lineHeight: 21 },
  small: { fontFamily: fonts.body, fontSize: size.tiny },
  previewCard: { paddingHorizontal: 0 },
  previewHead: { paddingHorizontal: 20, gap: 8 },
  list: { borderTopWidth: 1, borderBottomWidth: 1 },
});
